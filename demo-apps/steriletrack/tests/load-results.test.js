import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { resultBadgeClass, renderSummary } from '../public/features/load-results.js';

async function makeUser(app, role, email) {
  const user = app.store.collection('users').insert({ email, role, passwordHash: 'x' });
  const { token } = await startSession(app.store, user.id);
  return { user, headers: { cookie: 'sid=' + token } };
}

function makeLoad(app, overrides = {}) {
  return app.store.collection('loads').insert({
    number: 'LD-' + Math.random().toString(36).slice(2, 8),
    sterilizerId: 'ster-1',
    cycleType: 'steam',
    status: 'open',
    biRequired: false,
    biResult: null,
    physicalResult: null,
    chemicalResult: null,
    createdBy: 'someone',
    releasedBy: null,
    releasedAt: null,
    failedAt: null,
    ...overrides,
  });
}

function makeTray(app, overrides = {}) {
  return app.store.collection('trays').insert({
    code: 'TR-' + Math.random().toString(36).slice(2, 8),
    name: 'Tray',
    serviceLine: 'general',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status: 'in_load',
    currentLoadId: null,
    currentCaseId: null,
    sterileExpiryDate: null,
    ...overrides,
  });
}

test('FR-016: technician records both results pass on a non-biRequired load -> 200, status stays open, results stored', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech1@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'open');
  assert.equal(res.body.load.physicalResult, 'pass');
  assert.equal(res.body.load.chemicalResult, 'pass');
});

test('FR-016: steam load with implants (biRequired true) without biResult is refused with 400', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech2@example.com');
  const load = makeLoad(app, { biRequired: true });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'biological indicator result must be pass, fail or pending');
});

test('FR-016: biRequired false load with a biResult supplied is refused with 400', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech3@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'pass' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'biological indicator result is not applicable to this load');
});

test('FR-016: a physicalResult value other than pass or fail is refused with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech4@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'maybe', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'physicalResult must be pass or fail');
});

test('FR-016: a chemicalResult value other than pass or fail is refused with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech4b@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'nope' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'chemicalResult must be pass or fail');
});

test('FR-016: a biResult value other than pass, fail or pending on a biRequired load is refused with 400', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech5@example.com');
  const load = makeLoad(app, { biRequired: true });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'maybe' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'biological indicator result must be pass, fail or pending');
});

test('FR-016: recording physicalResult fail immediately fails the load and sends its trays to needs reprocessing', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech6@example.com');
  const load = makeLoad(app, { biRequired: false });
  const tray = makeTray(app, { currentLoadId: load.id, status: 'in_load' });
  const otherTray = makeTray(app, { currentLoadId: 'different-load', status: 'in_load' });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'fail', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'failed');
  assert.ok(res.body.load.failedAt);

  const updatedTray = app.store.collection('trays').get(tray.id);
  assert.equal(updatedTray.status, 'needsReprocessing');

  const unrelatedTray = app.store.collection('trays').get(otherTray.id);
  assert.equal(unrelatedTray.status, 'in_load');
});

test('FR-016: a steam load with implants, physical and chemical pass, and biResult pending remains Open', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech7@example.com');
  const load = makeLoad(app, { biRequired: true });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'pending' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'open');
  assert.equal(res.body.load.biResult, 'pending');
});

test('FR-016: a biological indicator result later recorded as fail for a load held pending fails the load and its trays', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech8@example.com');
  const load = makeLoad(app, { biRequired: true });
  const tray = makeTray(app, { currentLoadId: load.id, status: 'in_load' });

  const first = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'pending' }, headers);
  assert.equal(first.status, 200);
  assert.equal(first.body.load.status, 'open');

  const second = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'fail' }, headers);

  assert.equal(second.status, 200);
  assert.equal(second.body.load.status, 'failed');

  const updatedTray = app.store.collection('trays').get(tray.id);
  assert.equal(updatedTray.status, 'needsReprocessing');
});

test('FR-016: attempting to record results on a load that is not Open is refused with 400 naming the status', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech9@example.com');
  const load = makeLoad(app, { biRequired: false, status: 'failed' });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load must be Open to record results');
});

test('FR-016: a signed-in user who is not a technician is refused with 403', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'supervisor', 'super1@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass', chemicalResult: 'pass' }, headers);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-016: missing required fields are refused with 400', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app, 'technician', 'tech10@example.com');
  const load = makeLoad(app, { biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/results`, { physicalResult: 'pass' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: chemicalResult');
});

test('FR-016: resultBadgeClass maps pass, fail, pending and other values', () => {
  assert.equal(resultBadgeClass('pass'), 'green');
  assert.equal(resultBadgeClass('fail'), 'red');
  assert.equal(resultBadgeClass('pending'), 'amber');
  assert.equal(resultBadgeClass(null), '');
  assert.equal(resultBadgeClass(undefined), '');
  assert.equal(resultBadgeClass('other'), '');
});

test('FR-016: renderSummary with no load prompts to select a load above', () => {
  const html = renderSummary(null);
  assert.ok(html.includes('Select a load above to record its results.'));
  const html2 = renderSummary(undefined);
  assert.ok(html2.includes('Select a load above to record its results.'));
});

test('FR-016: renderSummary shows Biological only when biRequired is true', () => {
  const biLoad = { number: 'LD-123', status: 'open', biRequired: true, physicalResult: 'pass', chemicalResult: 'pass', biResult: 'pending' };
  const withBi = renderSummary(biLoad);
  assert.ok(withBi.includes('LD-123'));
  assert.ok(withBi.includes('Physical'));
  assert.ok(withBi.includes('Chemical'));
  assert.ok(withBi.includes('open'));
  assert.ok(withBi.includes('Biological'));

  const noBiLoad = { number: 'LD-456', status: 'open', biRequired: false, physicalResult: 'pass', chemicalResult: 'pass', biResult: null };
  const withoutBi = renderSummary(noBiLoad);
  assert.ok(withoutBi.includes('LD-456'));
  assert.ok(withoutBi.includes('Physical'));
  assert.ok(withoutBi.includes('Chemical'));
  assert.ok(withoutBi.includes('open'));
  assert.ok(!withoutBi.includes('Biological'));
});

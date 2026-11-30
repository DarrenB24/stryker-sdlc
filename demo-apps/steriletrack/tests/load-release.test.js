import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { renderRelease } from '../public/features/load-release.js';

async function makeUser(app, role, email) {
  const user = app.store.collection('users').insert({ email, role, passwordHash: 'x' });
  const { token } = await startSession(app.store, user.id);
  return { user, headers: { cookie: 'sid=' + token } };
}

function makeLoad(app, overrides = {}) {
  return app.store.collection('loads').insert({
    number: 'L-0001',
    sterilizerId: 'ster-1',
    cycleType: 'steam',
    status: 'open',
    biRequired: false,
    biResult: null,
    physicalResult: 'pass',
    chemicalResult: 'pass',
    createdBy: 'someone',
    releasedBy: null,
    releasedAt: null,
    failedAt: null,
    ...overrides,
  });
}

function makeTray(app, loadId, overrides = {}) {
  return app.store.collection('trays').insert({
    code: 'TR-00001',
    name: 'Tray',
    serviceLine: 'ortho',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status: 'in_load',
    currentLoadId: loadId,
    currentCaseId: null,
    sterileExpiryDate: null,
    ...overrides,
  });
}

test('FR-017 non-creator technician releases a qualifying load -> 200, status released', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id, biRequired: false });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'released');
  assert.equal(res.body.load.releasedBy, actor.user.id);
  assert.equal(typeof res.body.load.releasedAt, 'string');
  assert.ok(res.body.load.releasedAt.length > 0);
});

test('FR-017 the user who created the load cannot release it -> 400', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, creator.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'the user who releases a load must not be the one who created it');
});

test('FR-017 missing/failing physicalResult -> 400 physical result message', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id, physicalResult: null, chemicalResult: 'pass' });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load cannot be released: physical result is missing or not passing');
});

test('FR-017 failing physicalResult -> 400 physical result message', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id, physicalResult: 'fail', chemicalResult: 'pass' });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load cannot be released: physical result is missing or not passing');
});

test('FR-017 missing/failing chemicalResult with physical pass -> 400 chemical result message', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id, physicalResult: 'pass', chemicalResult: null });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load cannot be released: chemical result is missing or not passing');
});

test('FR-017 biRequired load with physical+chemical pass but biResult pending -> 400 bi result message', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, {
    createdBy: creator.user.id,
    biRequired: true,
    physicalResult: 'pass',
    chemicalResult: 'pass',
    biResult: 'pending',
  });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load cannot be released: biological indicator result is missing or not passing');
});

test('FR-017 biRequired load with physical+chemical pass but biResult null -> 400 bi result message', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, {
    createdBy: creator.user.id,
    biRequired: true,
    physicalResult: 'pass',
    chemicalResult: 'pass',
    biResult: null,
  });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load cannot be released: biological indicator result is missing or not passing');
});

test('FR-017 biRequired load with all three pass -> 200 released', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, {
    createdBy: creator.user.id,
    biRequired: true,
    physicalResult: 'pass',
    chemicalResult: 'pass',
    biResult: 'pass',
  });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'released');
});

test('FR-017 releasing with no session -> 401', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, {});

  assert.equal(res.status, 401);
});

test('FR-017 releasing a non-existent load id -> 404', async () => {
  const app = await createApp();
  const actor = await makeUser(app, 'technician', 'actor@example.com');

  const res = await app.inject('POST', '/api/loads/does-not-exist/release', null, actor.headers);

  assert.equal(res.status, 404);
});

test('FR-017 release succeeds for technician, coordinator, supervisor and auditor roles alike', async () => {
  const roles = ['technician', 'coordinator', 'supervisor', 'auditor'];
  for (const role of roles) {
    const app = await createApp();
    const creator = await makeUser(app, 'technician', `creator-${role}@example.com`);
    const actor = await makeUser(app, role, `actor-${role}@example.com`);
    const load = makeLoad(app, { createdBy: creator.user.id });

    const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

    assert.equal(res.status, 200, `role ${role} should succeed`);
    assert.equal(res.body.load.status, 'released');
  }
});

test('FR-017 wrap tray gets sterileExpiryDate = releasedAt + 30 days, status sterile, currentLoadId cleared', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });
  const tray = makeTray(app, load.id, { wrapping: 'wrap' });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  const expected = new Date(new Date(res.body.load.releasedAt).getTime() + 30 * 86400000).toISOString();
  const returnedTray = res.body.trays.find(t => t.id === tray.id);
  assert.ok(returnedTray);
  assert.equal(returnedTray.status, 'sterile');
  assert.equal(returnedTray.currentLoadId, null);
  assert.equal(returnedTray.sterileExpiryDate, expected);
});

test('FR-017 rigid_container tray gets sterileExpiryDate = releasedAt + 180 days', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });
  const tray = makeTray(app, load.id, { wrapping: 'rigid_container' });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  const expected = new Date(new Date(res.body.load.releasedAt).getTime() + 180 * 86400000).toISOString();
  const returnedTray = res.body.trays.find(t => t.id === tray.id);
  assert.ok(returnedTray);
  assert.equal(returnedTray.status, 'sterile');
  assert.equal(returnedTray.sterileExpiryDate, expected);
});

test('FR-017 a tray belonging to a different load is left untouched by the release', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });
  const otherLoad = makeLoad(app, { createdBy: creator.user.id, status: 'open' });
  const otherTray = makeTray(app, otherLoad.id, { wrapping: 'wrap', status: 'in_load' });

  const res = await app.inject('POST', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  assert.ok(!res.body.trays.find(t => t.id === otherTray.id));

  const stillThere = app.store.collection('trays').get(otherTray.id);
  assert.equal(stillThere.status, 'in_load');
  assert.equal(stillThere.currentLoadId, otherLoad.id);
  assert.equal(stillThere.sterileExpiryDate, null);
});

test('FR-017 GET /api/loads/:id/release returns canRelease:false for the creator', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });

  const res = await app.inject('GET', `/api/loads/${load.id}/release`, null, creator.headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.canRelease, false);
});

test('FR-017 GET /api/loads/:id/release returns canRelease:true for another user', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const actor = await makeUser(app, 'technician', 'actor@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });

  const res = await app.inject('GET', `/api/loads/${load.id}/release`, null, actor.headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.canRelease, true);
});

test('FR-017 GET /api/loads/:id/release with no session -> 401', async () => {
  const app = await createApp();
  const creator = await makeUser(app, 'technician', 'creator@example.com');
  const load = makeLoad(app, { createdBy: creator.user.id });

  const res = await app.inject('GET', `/api/loads/${load.id}/release`, null, {});

  assert.equal(res.status, 401);
});

test('FR-017 GET /api/loads/:id/release for non-existent load -> 404', async () => {
  const app = await createApp();
  const actor = await makeUser(app, 'technician', 'actor@example.com');

  const res = await app.inject('GET', '/api/loads/does-not-exist/release', null, actor.headers);

  assert.equal(res.status, 404);
});

test('FR-017 renderRelease with no load shows the select-a-load message', () => {
  const html1 = renderRelease(null, true);
  assert.ok(html1.includes('Select a load above to release it.'));

  const html2 = renderRelease(undefined, true);
  assert.ok(html2.includes('Select a load above to release it.'));
});

test('FR-017 renderRelease for a non-open load shows cannot-be-released and no enabled release button', () => {
  const html = renderRelease({ status: 'released' }, true);
  assert.ok(html.includes('cannot be released'));
  assert.ok(!html.includes('<button') || !html.includes('id="release-load-btn"'));
});

test('FR-017 renderRelease for an open load with canRelease true shows an enabled release button', () => {
  const html = renderRelease({ status: 'open' }, true);
  assert.ok(html.includes('<button'));
  assert.ok(html.includes('id="release-load-btn"'));
  assert.ok(!html.includes('disabled'));
});

test('FR-017 renderRelease for an open load with canRelease false shows the refusal message and a disabled button', () => {
  const html = renderRelease({ status: 'open' }, false);
  assert.ok(html.includes('Release is refused because you created this load — ask another user to release it'));
  assert.ok(html.includes('id="release-load-btn"'));
  assert.ok(html.includes('disabled'));
});

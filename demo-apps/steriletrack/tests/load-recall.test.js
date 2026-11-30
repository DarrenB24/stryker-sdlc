import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { recallConfirmMessage, renderRecallSection } from '../public/features/load-recall.js';
import { formatDate } from '../public/lib/ui.js';

let counter = 0;
function uniq(prefix) {
  counter += 1;
  return `${prefix}-${counter}`;
}

async function createActor(app, role) {
  const user = app.store.collection('users').insert({
    email: uniq(role) + '@example.com',
    role,
    passwordHash: 'x',
  });
  const { token } = await startSession(app.store, user.id);
  return { user, cookie: 'sid=' + token };
}

function createLoad(app, overrides = {}) {
  return app.store.collection('loads').insert({
    number: overrides.number || uniq('LD'),
    sterilizerId: 'ST-1',
    cycleType: 'steam',
    status: overrides.status || 'open',
    physicalResult: null,
    chemicalResult: null,
    biRequired: false,
    biResult: null,
    createdBy: overrides.createdBy || 'someone-else',
    releasedBy: null,
    releasedAt: null,
    failedAt: null,
  });
}

function createTray(app, status, overrides = {}) {
  return app.store.collection('trays').insert({
    code: overrides.code || uniq('TR'),
    name: 'Tray',
    serviceLine: 'ortho',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status,
    currentLoadId: null,
    currentCaseId: null,
    sterileExpiryDate: null,
  });
}

function addToLoad(app, loadId, trayId) {
  return app.store.collection('loadTrays').insert({
    loadId,
    trayId,
    addedAt: new Date().toISOString(),
  });
}

function createCase(app, caseNumber) {
  return app.store.collection('cases').insert({
    caseNumber,
    dateTime: '2026-01-01T00:00:00.000Z',
    operatingRoom: 'OR1',
    requestedBy: 'someone',
  });
}

function createIssuance(app, caseId, trayId) {
  return app.store.collection('issuances').insert({
    caseId,
    trayId,
    issuedBy: 'someone',
    issuedAt: '2026-01-01T00:00:00.000Z',
    returnedBy: null,
    returnedAt: null,
  });
}

// ---------- POST /api/loads/:id/recall ----------

test('FR-021: supervisor recalls an Open load and it is accepted', async () => {
  const app = await createApp();
  const { cookie, user } = await createActor(app, 'supervisor');
  const load = createLoad(app, { status: 'open' });

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  assert.equal(res.body.recall.loadId, load.id);
  assert.equal(res.body.recall.initiatedBy, user.id);
  assert.equal(typeof res.body.recall.initiatedAt, 'string');
  assert.ok(res.body.recall.initiatedAt.length > 0);
});

test('FR-021: supervisor recalls a Released load and it is accepted', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app, { status: 'released' });

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  assert.equal(res.body.recall.loadId, load.id);
});

test('FR-021: supervisor recalls a Failed load and it is accepted', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app, { status: 'failed' });

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  assert.equal(res.body.recall.loadId, load.id);
});

test('FR-021: recall lists every distinct case any of the load\'s trays was ever issued to', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const tray1 = createTray(app, 'sterile');
  const tray2 = createTray(app, 'issued');
  addToLoad(app, load.id, tray1.id);
  addToLoad(app, load.id, tray2.id);

  const caseA = createCase(app, 'CASE-A');
  const caseB = createCase(app, 'CASE-B');

  createIssuance(app, caseA.id, tray1.id);
  createIssuance(app, caseB.id, tray1.id);
  createIssuance(app, caseA.id, tray2.id); // same case again, must be deduped

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  assert.deepEqual(
    res.body.cases.map((c) => c.caseNumber),
    ['CASE-A', 'CASE-B']
  );
});

test('FR-021: recall lists every tray of the load that is currently Sterile', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const sterileTray1 = createTray(app, 'sterile');
  const sterileTray2 = createTray(app, 'sterile');
  const issuedTray = createTray(app, 'issued');
  addToLoad(app, load.id, sterileTray1.id);
  addToLoad(app, load.id, sterileTray2.id);
  addToLoad(app, load.id, issuedTray.id);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  const quarantinedIds = res.body.quarantinedTrays.map((t) => t.id);
  assert.ok(quarantinedIds.includes(sterileTray1.id));
  assert.ok(quarantinedIds.includes(sterileTray2.id));
  assert.ok(!quarantinedIds.includes(issuedTray.id));
});

test('FR-021: recall turns every currently Sterile tray of the load into Quarantined', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const sterileTray = createTray(app, 'sterile');
  addToLoad(app, load.id, sterileTray.id);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  const updated = app.store.collection('trays').get(sterileTray.id);
  assert.equal(updated.status, 'quarantined');
});

test('FR-021: non-Sterile trays of the recalled load are left unchanged', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const statuses = [
    'issued',
    'decontamination',
    'assembled',
    'in_load',
    'needs_repair',
    'needs_reprocessing',
  ];
  const trays = statuses.map((status) => createTray(app, status));
  trays.forEach((tray) => addToLoad(app, load.id, tray.id));

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 201);
  for (let i = 0; i < trays.length; i += 1) {
    const stored = app.store.collection('trays').get(trays[i].id);
    assert.equal(stored.status, statuses[i]);
  }
  const quarantinedIds = res.body.quarantinedTrays.map((t) => t.id);
  trays.forEach((tray) => {
    assert.ok(!quarantinedIds.includes(tray.id));
  });
});

test('FR-021: a non-supervisor (technician) is refused with 403 and no recall row is inserted', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'technician');
  const load = createLoad(app);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
  assert.equal(app.store.collection('recalls').all({ loadId: load.id }).length, 0);
});

test('FR-021: a non-supervisor (or_coordinator) is refused with 403 and no recall row is inserted', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'or_coordinator');
  const load = createLoad(app);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
  assert.equal(app.store.collection('recalls').all({ loadId: load.id }).length, 0);
});

test('FR-021: a non-supervisor (auditor) is refused with 403 and no recall row is inserted', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'auditor');
  const load = createLoad(app);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
  assert.equal(app.store.collection('recalls').all({ loadId: load.id }).length, 0);
});

test('FR-021: a signed-out caller is refused with 403 and no recall row is inserted', async () => {
  const app = await createApp();
  const load = createLoad(app);

  const res = await app.inject('POST', `/api/loads/${load.id}/recall`, null, {});

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
  assert.equal(app.store.collection('recalls').all({ loadId: load.id }).length, 0);
});

test('FR-021: recalling a non-existent load returns 404', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');

  const res = await app.inject('POST', '/api/loads/does-not-exist/recall', null, { cookie });

  assert.equal(res.status, 404);
  assert.deepEqual(res.body, { error: 'load not found' });
});

test('FR-021: recalling an already-recalled load is allowed and inserts another recall row', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const first = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });
  const second = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(first.status, 201);
  assert.equal(second.status, 201);
  assert.equal(app.store.collection('recalls').all({ loadId: load.id }).length, 2);
});

// ---------- GET /api/loads/:id/recall ----------

test('FR-022: a supervisor who opens a load\'s recall record sees who recalled it, when, the cases and the trays quarantined', async () => {
  const app = await createApp();
  const { cookie: supervisorCookie, user: supervisor } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const sterileTray = createTray(app, 'sterile');
  addToLoad(app, load.id, sterileTray.id);
  const theCase = createCase(app, 'CASE-X');
  createIssuance(app, theCase.id, sterileTray.id);

  const postRes = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });
  assert.equal(postRes.status, 201);

  const getRes = await app.inject('GET', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });

  assert.equal(getRes.status, 200);
  assert.equal(getRes.body.recall.loadId, load.id);
  assert.equal(getRes.body.recall.initiatedBy, supervisor.id);
  assert.ok(getRes.body.recall.initiatedAt);
  assert.deepEqual(getRes.body.cases.map((c) => c.caseNumber), ['CASE-X']);
  assert.deepEqual(getRes.body.quarantinedTrays.map((t) => t.id), [sterileTray.id]);
});

test('FR-022: an auditor who opens a load\'s recall record sees the same recall shape as a supervisor', async () => {
  const app = await createApp();
  const { cookie: supervisorCookie } = await createActor(app, 'supervisor');
  const { cookie: auditorCookie } = await createActor(app, 'auditor');
  const load = createLoad(app);

  const postRes = await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });
  assert.equal(postRes.status, 201);

  const getRes = await app.inject('GET', `/api/loads/${load.id}/recall`, null, { cookie: auditorCookie });

  assert.equal(getRes.status, 200);
  assert.equal(getRes.body.recall.loadId, load.id);
  assert.equal(getRes.body.recall.id, postRes.body.recall.id);
});

test('FR-022: a non-supervisor/non-auditor (technician) is refused viewing a recall record with 403', async () => {
  const app = await createApp();
  const { cookie: supervisorCookie } = await createActor(app, 'supervisor');
  const { cookie: technicianCookie } = await createActor(app, 'technician');
  const load = createLoad(app);
  await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });

  const res = await app.inject('GET', `/api/loads/${load.id}/recall`, null, { cookie: technicianCookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-022: a non-supervisor/non-auditor (or_coordinator) is refused viewing a recall record with 403', async () => {
  const app = await createApp();
  const { cookie: supervisorCookie } = await createActor(app, 'supervisor');
  const { cookie: coordinatorCookie } = await createActor(app, 'or_coordinator');
  const load = createLoad(app);
  await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });

  const res = await app.inject('GET', `/api/loads/${load.id}/recall`, null, { cookie: coordinatorCookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-022: a signed-out caller is refused viewing a recall record with 403', async () => {
  const app = await createApp();
  const { cookie: supervisorCookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);
  await app.inject('POST', `/api/loads/${load.id}/recall`, null, { cookie: supervisorCookie });

  const res = await app.inject('GET', `/api/loads/${load.id}/recall`, null, {});

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-022: viewing a recall record before any recall was performed returns 404', async () => {
  const app = await createApp();
  const { cookie } = await createActor(app, 'supervisor');
  const load = createLoad(app);

  const res = await app.inject('GET', `/api/loads/${load.id}/recall`, null, { cookie });

  assert.equal(res.status, 404);
  assert.deepEqual(res.body, { error: 'Load has not been recalled' });
});

// ---------- UI: recallConfirmMessage ----------

test('FR-023: recallConfirmMessage names the load\'s number and warns Sterile trays will be quarantined', () => {
  const message = recallConfirmMessage({ number: 'LD-0042' });
  assert.equal(
    message,
    'Recalling load LD-0042 will quarantine its Sterile trays and cannot be undone'
  );
});

// ---------- UI: renderRecallSection ----------

test('FR-023: renderRecallSection with no load prompts to select a load and shows no recall button', () => {
  const output = renderRecallSection(null, null);
  assert.ok(output.includes('Select a load above'));
  assert.ok(!output.includes('id="recall-load-btn"'));
});

test('FR-023: renderRecallSection with no load (undefined) prompts to select a load', () => {
  const output = renderRecallSection(undefined, null);
  assert.ok(output.includes('Select a load above'));
});

test('FR-023: renderRecallSection always offers the recall button and error container once a load is selected', () => {
  for (const status of ['open', 'released', 'failed']) {
    const output = renderRecallSection({ id: 'load-1', number: 'LD-1', status }, null);
    assert.ok(output.includes('<button'));
    assert.ok(output.includes('id="recall-load-btn"'));
    assert.ok(output.includes('id="recall-error"'));
  }
});

test('FR-023: renderRecallSection does not show a Recall record panel when there is no recallInfo', () => {
  const output = renderRecallSection({ id: 'load-1', number: 'LD-1', status: 'open' }, null);
  assert.ok(!output.includes('Recall record'));
});

test('FR-023: renderRecallSection shows the full Recall record panel when recallInfo is present', () => {
  const recallInfo = {
    recall: { initiatedBy: 'user-99', initiatedAt: '2026-01-10T12:00:00.000Z' },
    cases: [{ caseNumber: 'CASE-A' }, { caseNumber: 'CASE-B' }],
    quarantinedTrays: [{ code: 'TR-001' }, { code: 'TR-002' }],
  };
  const output = renderRecallSection({ id: 'load-1', number: 'LD-1', status: 'open' }, recallInfo);

  assert.ok(output.includes('Recall record'));
  assert.ok(output.includes('Recalled by'));
  assert.ok(output.includes('Recalled at'));
  assert.ok(output.includes('user-99'));
  assert.ok(output.includes(formatDate(recallInfo.recall.initiatedAt)));
  assert.ok(output.includes("Cases the load's trays were issued to"));
  assert.ok(output.includes('Trays quarantined'));
  assert.ok(output.includes('CASE-A'));
  assert.ok(output.includes('CASE-B'));
  assert.ok(output.includes('TR-001'));
  assert.ok(output.includes('TR-002'));
});

test('FR-023: renderRecallSection shows No cases when cases is empty', () => {
  const recallInfo = {
    recall: { initiatedBy: 'user-99', initiatedAt: '2026-01-10T12:00:00.000Z' },
    cases: [],
    quarantinedTrays: [{ code: 'TR-001' }],
  };
  const output = renderRecallSection({ id: 'load-1', number: 'LD-1', status: 'open' }, recallInfo);

  assert.ok(output.includes('No cases'));
});

test('FR-023: renderRecallSection shows No trays were quarantined when quarantinedTrays is empty', () => {
  const recallInfo = {
    recall: { initiatedBy: 'user-99', initiatedAt: '2026-01-10T12:00:00.000Z' },
    cases: [{ caseNumber: 'CASE-A' }],
    quarantinedTrays: [],
  };
  const output = renderRecallSection({ id: 'load-1', number: 'LD-1', status: 'open' }, recallInfo);

  assert.ok(output.includes('No trays were quarantined'));
});

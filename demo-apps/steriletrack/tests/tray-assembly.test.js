import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { HELD_STATUSES, canSendToDecontamination, renderSection } from '../public/features/tray-assembly.js';

async function makeUser(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role,
  });
  const { cookie } = await startSession(app.store, user.id);
  return { user, cookie };
}

function makeTray(app, overrides = {}) {
  return app.store.collection('trays').insert({
    code: 'TR-00001',
    name: 'Basic Set',
    serviceLine: 'General',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status: 'decontamination',
    sterileExpiryDate: null,
    currentLoadId: null,
    currentCaseId: null,
    ...overrides,
  });
}

function makeInstrument(app, trayId, overrides = {}) {
  return app.store.collection('trayInstruments').insert({
    trayId,
    name: 'Scissors',
    expectedCount: 2,
    ...overrides,
  });
}

test('FR-013 assembles a tray when every found count matches and nothing is damaged', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app);
  const inst1 = makeInstrument(app, tray.id, { name: 'Scissors', expectedCount: 2 });
  const inst2 = makeInstrument(app, tray.id, { name: 'Forceps', expectedCount: 1 });

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, {
    counts: [
      { trayInstrumentId: inst1.id, foundCount: 2, damaged: false },
      { trayInstrumentId: inst2.id, foundCount: 1, damaged: false },
    ],
  }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.status, 'assembled');
  assert.equal(res.body.assemblyRecord.outcome, 'assembled');
  assert.equal(res.body.assemblyRecord.trayId, tray.id);

  const counts = app.store.collection('assemblyCounts').all({ assemblyRecordId: res.body.assemblyRecord.id });
  assert.equal(counts.length, 2);
});

test('FR-013 sets needsRepair when a found count mismatches', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app);
  const inst1 = makeInstrument(app, tray.id, { name: 'Scissors', expectedCount: 2 });

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, {
    counts: [{ trayInstrumentId: inst1.id, foundCount: 1, damaged: false }],
  }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.status, 'needsRepair');
  assert.equal(res.body.assemblyRecord.outcome, 'needsRepair');
});

test('FR-013 sets needsRepair when any instrument is marked damaged', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app);
  const inst1 = makeInstrument(app, tray.id, { name: 'Scissors', expectedCount: 2 });

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, {
    counts: [{ trayInstrumentId: inst1.id, foundCount: 2, damaged: true }],
  }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.status, 'needsRepair');
  assert.equal(res.body.assemblyRecord.outcome, 'needsRepair');
});

test('FR-013 rejects a negative or non-integer found count with 400', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');

  const trayA = makeTray(app);
  const instA = makeInstrument(app, trayA.id, { name: 'Scissors', expectedCount: 2 });
  const resA = await app.inject('POST', `/api/trays/${trayA.id}/assembly`, {
    counts: [{ trayInstrumentId: instA.id, foundCount: -1, damaged: false }],
  }, { cookie });
  assert.equal(resA.status, 400);
  assert.equal(resA.body.error, 'Scissors found count must be a whole number of 0 or more');

  const trayB = makeTray(app);
  const instB = makeInstrument(app, trayB.id, { name: 'Forceps', expectedCount: 1 });
  const resB = await app.inject('POST', `/api/trays/${trayB.id}/assembly`, {
    counts: [{ trayInstrumentId: instB.id, foundCount: 1.5, damaged: false }],
  }, { cookie });
  assert.equal(resB.status, 400);
  assert.equal(resB.body.error, 'Forceps found count must be a whole number of 0 or more');
});

test('FR-013 rejects assembly when the tray is not in Decontamination with 400', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app, { status: 'sterile' });

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, { counts: [] }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be in Decontamination to record assembly');
});

test('FR-013 rejects assembly for a non-technician with 403', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'supervisor');
  const tray = makeTray(app);

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, { counts: [] }, { cookie });

  assert.equal(res.status, 403);
});

test('FR-013 rejects counts missing an instrument with 400 naming it', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app);
  const inst1 = makeInstrument(app, tray.id, { name: 'Scissors', expectedCount: 2 });
  makeInstrument(app, tray.id, { name: 'Forceps', expectedCount: 1 });

  const res = await app.inject('POST', `/api/trays/${tray.id}/assembly`, {
    counts: [{ trayInstrumentId: inst1.id, foundCount: 2, damaged: false }],
  }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'missing found count for Forceps');
});

test('FR-014 returns a held tray to Decontamination', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');

  for (const status of ['needsRepair', 'needsReprocessing', 'quarantined']) {
    const tray = makeTray(app, { status });
    const res = await app.inject('POST', `/api/trays/${tray.id}/decontaminate`, {}, { cookie });
    assert.equal(res.status, 200);
    assert.equal(res.body.tray.status, 'decontamination');
  }
});

test('FR-014 rejects the return for a tray not in a held status with 400', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'technician');
  const tray = makeTray(app, { status: 'sterile' });

  const res = await app.inject('POST', `/api/trays/${tray.id}/decontaminate`, {}, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Needs repair, Needs reprocessing or Quarantined');
});

test('FR-014 rejects the return for a non-technician with 403', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'supervisor');
  const tray = makeTray(app, { status: 'needsRepair' });

  const res = await app.inject('POST', `/api/trays/${tray.id}/decontaminate`, {}, { cookie });

  assert.equal(res.status, 403);
});

test('UR-004 HELD_STATUSES lists the three held statuses', () => {
  assert.deepEqual(HELD_STATUSES, ['needsRepair', 'needsReprocessing', 'quarantined']);
});

test('UR-004 canSendToDecontamination is true only for held statuses', () => {
  assert.equal(canSendToDecontamination({ status: 'needsRepair' }), true);
  assert.equal(canSendToDecontamination({ status: 'needsReprocessing' }), true);
  assert.equal(canSendToDecontamination({ status: 'quarantined' }), true);
  assert.equal(canSendToDecontamination({ status: 'sterile' }), false);
  assert.equal(canSendToDecontamination(null), false);
  assert.equal(canSendToDecontamination(undefined), false);
});

test('UR-004 renderSection shows the empty-state message and no form when no tray is selected', () => {
  const output = renderSection(null, []);
  assert.ok(output.includes('Select a tray above to record assembly or send it to Decontamination.'));
  assert.ok(!output.includes('Save assembly'));
  assert.ok(!output.includes('Send to decontamination'));
});

test('UR-004 renderSection shows the assembly form with a field per instrument', () => {
  const instruments = [
    { id: 'i1', name: 'Scissors', expectedCount: 2 },
    { id: 'i2', name: 'Forceps', expectedCount: 1 },
  ];
  const output = renderSection({ id: 't1', status: 'decontamination' }, instruments);

  assert.ok(output.includes('Record assembly'));
  assert.ok(output.includes('<form'));
  assert.ok(output.includes('data-role="assembly-form"'));
  assert.ok(output.includes('Save assembly'));
  assert.ok(output.includes('Scissors'));
  assert.ok(output.includes('name="foundCount-i1"'));
  assert.ok(output.includes('name="damaged-i1"'));
  assert.ok(output.includes('Forceps'));
  assert.ok(output.includes('name="foundCount-i2"'));
  assert.ok(output.includes('name="damaged-i2"'));
  assert.ok(!output.includes('Send to decontamination'));
});

test('UR-004 renderSection shows Send to decontamination for a held status', () => {
  const output = renderSection({ id: 't1', status: 'needsRepair' }, []);
  assert.ok(output.includes('Send to decontamination'));
});

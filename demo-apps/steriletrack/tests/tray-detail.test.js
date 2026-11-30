import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function createSession(store, role) {
  const user = store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
  });
  const { token } = await startSession(store, user.id);
  return { user, cookie: `sid=${token}` };
}

function makeTray(store, overrides = {}) {
  return store.collection('trays').insert({
    code: overrides.code || `TR-${Math.floor(Math.random() * 100000)}`,
    name: overrides.name || 'Basic Tray',
    serviceLine: overrides.serviceLine || 'General Surgery',
    method: overrides.method || 'steam',
    wrapping: overrides.wrapping || 'wrap',
    hasImplants: overrides.hasImplants ?? false,
    status: overrides.status || 'available',
    sterileExpiryDate: overrides.sterileExpiryDate ?? null,
    currentLoadId: overrides.currentLoadId ?? null,
    currentCaseId: overrides.currentCaseId ?? null,
  });
}

test('FR-009 supervisor edits a tray and status is unchanged', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store, { name: 'Old Name', status: 'in-use' });

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    { name: 'New Name', serviceLine: 'Orthopedics' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.name, 'New Name');
  assert.equal(res.body.tray.serviceLine, 'Orthopedics');
  assert.equal(res.body.tray.status, 'in-use');
  assert.ok(Array.isArray(res.body.instruments));
});

test('FR-009 audit records old and new values of changed fields', async () => {
  const app = await createApp();
  const store = app.store;
  const { user: supervisor, cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store, { name: 'Old Name' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { name: 'Updated Name' }, { cookie });
  assert.equal(res.status, 200);

  const entries = store.collection('audit').all({ entityId: tray.id, action: 'edit' });
  assert.ok(entries.length >= 1);
  const entry = entries[entries.length - 1];
  assert.equal(entry.actorId, supervisor.id);
  assert.equal(entry.entityType, 'tray');
  assert.equal(entry.before.name, 'Old Name');
  assert.equal(entry.after.name, 'Updated Name');
});

test('FR-009 rejects an invalid method with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { method: 'autoclave' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'method must be one of: steam, low_temperature');
});

test('FR-009 rejects an invalid wrapping with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { wrapping: 'plastic bag' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'wrapping must be one of: wrap, rigid_container');
});

test('FR-009 accepts editing method and wrapping to FR-008-valid values and leaves status unchanged', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store, { method: 'steam', wrapping: 'wrap', status: 'in-use' });

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    { method: 'low_temperature', wrapping: 'rigid_container' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.method, 'low_temperature');
  assert.equal(res.body.tray.wrapping, 'rigid_container');
  assert.equal(res.body.tray.status, 'in-use');
});

test('FR-009 rejects an invalid tray id pattern on code edit with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: 'NOT-A-VALID-ID' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray id must be "TR-" followed by 5 digits');
});

test('FR-009 rejects a code edit that collides with another tray with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const other = makeTray(store, { code: 'TR-99999' });
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: other.code }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray id already in use');
});

test('FR-009 accepts a valid, unique new code and persists it', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store, { code: 'TR-00001' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: 'TR-00002' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.code, 'TR-00002');
});

test('FR-009 rejects a negative instrument expectedCount with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    { instruments: [{ name: 'Scissors', expectedCount: -1 }] },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'instruments[0].expectedCount must be a whole number 0 or more');
});

test('FR-009 rejects an instrument id that does not belong to the tray with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    { instruments: [{ id: 'nonexistent-id', name: 'Scissors', expectedCount: 2 }] },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'instruments[0].id not found on this tray');
});

test('FR-009 edit updates an existing instrument by id and inserts a new one without an id', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'supervisor');
  const tray = makeTray(store);
  const existing = store.collection('trayInstruments').insert({
    trayId: tray.id,
    name: 'Forceps',
    expectedCount: 1,
  });

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    {
      instruments: [
        { id: existing.id, name: 'Forceps', expectedCount: 3 },
        { name: 'Clamp', expectedCount: 2 },
      ],
    },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.instruments.length, 2);
  const updated = res.body.instruments.find((i) => i.id === existing.id);
  assert.equal(updated.expectedCount, 3);
  const inserted = res.body.instruments.find((i) => i.name === 'Clamp');
  assert.ok(inserted);
  assert.equal(inserted.expectedCount, 2);
});

test('FR-009 edit is refused with 403 for a non-supervisor', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { name: 'Attempted Name' }, { cookie });

  assert.equal(res.status, 403);
});

test('FR-009 edit is refused with 401 for no session', async () => {
  const app = await createApp();
  const store = app.store;
  const tray = makeTray(store);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { name: 'Attempted Name' }, {});

  assert.equal(res.status, 401);
});

test('FR-011 history lists assembly, load, issuance and return events newest first', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');
  const tray = makeTray(store);

  const caseRecord = store.collection('cases').insert({
    caseNumber: 'CASE-123',
    dateTime: new Date().toISOString(),
    operatingRoom: 'OR1',
    requestedBy: 'dr-x',
  });

  const t0 = Date.parse('2026-01-01T00:00:00.000Z');
  const assembly = store.collection('assemblyRecords').insert({
    trayId: tray.id,
    performedBy: 'tech1',
    performedAt: new Date(t0).toISOString(),
    outcome: 'pass',
  });

  const load = store.collection('loads').insert({
    number: 'L-100',
    sterilizerId: 'S1',
    cycleType: 'standard',
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: null,
    biRequired: true,
    biResult: null,
    createdBy: 'tech1',
    releasedBy: 'sup1',
    releasedAt: new Date(t0 + 1000).toISOString(),
    failedAt: null,
  });
  const loadTray = store.collection('loadTrays').insert({
    loadId: load.id,
    trayId: tray.id,
    addedAt: new Date(t0 + 2000).toISOString(),
  });

  const issuance = store.collection('issuances').insert({
    caseId: caseRecord.id,
    trayId: tray.id,
    issuedBy: 'nurse1',
    issuedAt: new Date(t0 + 3000).toISOString(),
    returnedBy: 'nurse1',
    returnedAt: new Date(t0 + 4000).toISOString(),
  });

  const res = await app.inject('GET', `/api/trays/${tray.id}/history`, null, { cookie });

  assert.equal(res.status, 200);
  const events = res.body.events;
  assert.equal(events.length, 4);

  const types = events.map((e) => e.type);
  assert.deepEqual(types, ['return', 'issuance', 'load', 'assembly']);

  for (const e of events) {
    assert.ok('type' in e && 'at' in e && 'details' in e);
  }

  assert.ok(events[0].details.includes('CASE-123'));
  assert.ok(events[1].details.includes('CASE-123'));
  assert.ok(events[2].details.includes('L-100'));
  assert.ok(events[2].details.includes('standard'));
  assert.ok(events[2].details.includes('released'));
  assert.ok(events[2].details.includes('pending'));
  assert.ok(events[3].details.includes('pass'));
});

test('FR-011 returns an empty events array for a tray with no activity', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');
  const tray = makeTray(store);

  const res = await app.inject('GET', `/api/trays/${tray.id}/history`, null, { cookie });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body.events, []);
});

test('FR-011 history is refused with 401 for no session', async () => {
  const app = await createApp();
  const store = app.store;
  const tray = makeTray(store);

  const res = await app.inject('GET', `/api/trays/${tray.id}/history`, null, {});

  assert.equal(res.status, 401);
});

test('FR-011 history returns 404 for a tray that does not exist', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');

  const res = await app.inject('GET', `/api/trays/does-not-exist/history`, null, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Tray not found');
});

test('FR-011 responds within 2 seconds for 50,000 stored events', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');
  const tray = makeTray(store, { code: 'TR-PERF' });

  const loads = [];
  for (let i = 0; i < 100; i++) {
    loads.push(
      store.collection('loads').insert({
        number: `L-${i}`,
        sterilizerId: 'S1',
        cycleType: 'standard',
        status: 'released',
        physicalResult: 'pass',
        chemicalResult: 'pass',
        biRequired: false,
        biResult: null,
        createdBy: 'tech1',
        releasedBy: 'sup1',
        releasedAt: new Date().toISOString(),
        failedAt: null,
      })
    );
  }

  const now = Date.now();
  const assemblyRecords = store.collection('assemblyRecords');
  const loadTrays = store.collection('loadTrays');
  const issuances = store.collection('issuances');

  for (let i = 0; i < 20000; i++) {
    assemblyRecords.insert({
      trayId: i < 5 ? tray.id : `other-tray-${i % 500}`,
      performedBy: 'tech1',
      performedAt: new Date(now - i).toISOString(),
      outcome: 'pass',
    });
  }

  for (let i = 0; i < 20000; i++) {
    loadTrays.insert({
      loadId: loads[i % 100].id,
      trayId: i < 5 ? tray.id : `other-tray-${i % 500}`,
      addedAt: new Date(now - i).toISOString(),
    });
  }

  for (let i = 0; i < 10000; i++) {
    issuances.insert({
      caseId: `case-${i % 20}`,
      trayId: i < 5 ? tray.id : `other-tray-${i % 500}`,
      issuedBy: 'nurse1',
      issuedAt: new Date(now - i).toISOString(),
      returnedBy: null,
      returnedAt: null,
    });
  }

  const start = Date.now();
  const res = await app.inject('GET', `/api/trays/${tray.id}/history`, null, { cookie });
  const elapsed = Date.now() - start;

  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.events));
  assert.ok(elapsed < 2000, `expected response within 2000ms, took ${elapsed}ms`);
});

test('UR-003 GET single tray returns the tray and its instruments', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');
  const tray = makeTray(store, { name: 'Viewable Tray' });
  store.collection('trayInstruments').insert({ trayId: tray.id, name: 'Scalpel', expectedCount: 2 });

  const res = await app.inject('GET', `/api/trays/${tray.id}`, null, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.name, 'Viewable Tray');
  assert.equal(res.body.instruments.length, 1);
  assert.equal(res.body.instruments[0].name, 'Scalpel');
});

test('UR-003 GET single tray is refused with 401 for no session', async () => {
  const app = await createApp();
  const store = app.store;
  const tray = makeTray(store);

  const res = await app.inject('GET', `/api/trays/${tray.id}`, null, {});

  assert.equal(res.status, 401);
});

test('UR-003 GET single tray returns 404 when the tray does not exist', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookie } = await createSession(store, 'technician');

  const res = await app.inject('GET', `/api/trays/does-not-exist`, null, { cookie });

  assert.equal(res.status, 404);
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signedInHeaders(app) {
  const user = app.store.collection('users').insert({
    email: 'tester@example.com',
    passwordHash: 'not-a-real-hash',
  });
  const { cookie } = await startSession(app.store, user.id);
  // `cookie` is a Set-Cookie header value (name=value; HttpOnly; ...);
  // only the leading name=value pair is valid on an outgoing request.
  const nameValue = cookie.split(';')[0].trim();
  return { cookie: nameValue };
}

function insertEquipment(app, overrides = {}) {
  return app.store.collection('equipment').insert({
    assetTag: 'TR-00001',
    name: 'Equipment',
    category: 'General',
    location: 'Lab A',
    status: 'Available',
    calibrationDueDate: '2027-01-01T00:00:00.000Z',
    ...overrides,
  });
}

test('FR-008 not signed in returns 401 with error message', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/equipment', undefined, {});
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('FR-008 matches items by partial, case-insensitive name and returns status and calibrationDueDate', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00010', name: 'Drill Press', status: 'Available', calibrationDueDate: '2027-05-01T00:00:00.000Z' });
  insertEquipment(app, { assetTag: 'TR-00011', name: 'Band Saw', status: 'Available' });

  const res = await app.inject('GET', '/api/equipment?text=drill', undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
  assert.equal(res.body[0].status, 'Available');
  assert.equal(res.body[0].calibrationDueDate, '2027-05-01T00:00:00.000Z');
});

test('FR-008 matches items by partial, case-insensitive assetTag', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00099', name: 'Oscilloscope' });
  insertEquipment(app, { assetTag: 'TR-00001', name: 'Multimeter' });

  const res = await app.inject('GET', '/api/equipment?text=0099', undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
});

test('FR-008 filters by exact category and excludes non-matching items', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00001', category: 'Power Tool' });
  insertEquipment(app, { assetTag: 'TR-00002', category: 'Hand Tool' });

  const res = await app.inject('GET', '/api/equipment?category=' + encodeURIComponent('Power Tool'), undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
});

test('FR-008 filters by exact location and excludes non-matching items', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00001', location: 'Lab B' });
  insertEquipment(app, { assetTag: 'TR-00002', location: 'Lab C' });

  const res = await app.inject('GET', '/api/equipment?location=' + encodeURIComponent('Lab B'), undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
});

test('FR-008 filters by exact status and excludes non-matching items', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00001', status: 'In use' });
  insertEquipment(app, { assetTag: 'TR-00002', status: 'Available' });

  const res = await app.inject('GET', '/api/equipment?status=' + encodeURIComponent('In use'), undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
});

test('FR-008 combined category and location filters apply together (AND)', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const match = insertEquipment(app, { assetTag: 'TR-00001', category: 'Power Tool', location: 'Lab B' });
  insertEquipment(app, { assetTag: 'TR-00002', category: 'Power Tool', location: 'Lab C' });
  insertEquipment(app, { assetTag: 'TR-00003', category: 'Hand Tool', location: 'Lab B' });

  const qs = 'category=' + encodeURIComponent('Power Tool') + '&location=' + encodeURIComponent('Lab B');
  const res = await app.inject('GET', '/api/equipment?' + qs, undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, match.id);
});

test('FR-008 excludes retired items when includeRetired is not set', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  insertEquipment(app, { assetTag: 'TR-00001', status: 'Retired' });
  const available = insertEquipment(app, { assetTag: 'TR-00002', status: 'Available' });

  const res = await app.inject('GET', '/api/equipment', undefined, headers);

  assert.equal(res.status, 200);
  const ids = res.body.map((item) => item.id);
  assert.ok(ids.includes(available.id));
  assert.equal(res.body.some((item) => item.status === 'Retired'), false);
});

test('FR-008 excludes retired items when includeRetired=false explicitly', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  insertEquipment(app, { assetTag: 'TR-00001', status: 'Retired' });

  const res = await app.inject('GET', '/api/equipment?includeRetired=false', undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 0);
});

test('FR-008 includes retired items when includeRetired=true', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const retired = insertEquipment(app, { assetTag: 'TR-00001', status: 'Retired' });
  const available = insertEquipment(app, { assetTag: 'TR-00002', status: 'Available' });

  const res = await app.inject('GET', '/api/equipment?includeRetired=true', undefined, headers);

  assert.equal(res.status, 200);
  const ids = res.body.map((item) => item.id);
  assert.ok(ids.includes(retired.id));
  assert.ok(ids.includes(available.id));
});

test('FR-008 excludes items retired via POST /api/equipment/:id/retire (lowercase status) by default', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const manager = app.store.collection('users').insert({ email: 'manager@example.com', passwordHash: 'x', role: 'lab_manager' });
  const managerSession = await startSession(app.store, manager.id);
  const managerHeaders = { cookie: managerSession.cookie.split(';')[0].trim() };
  const item = insertEquipment(app, { assetTag: 'TR-00077', status: 'Available' });

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, managerHeaders);
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const res = await app.inject('GET', '/api/equipment', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.some(i => i.id === item.id), false);
});

test('NFR-001 returns results within 2 seconds at 500 equipment / 10,000 booking scale', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);

  for (let i = 0; i < 500; i += 1) {
    insertEquipment(app, {
      assetTag: `TR-${String(i).padStart(5, '0')}`,
      name: i === 250 ? 'Findable Drill' : `Item ${i}`,
    });
  }
  for (let i = 0; i < 10000; i += 1) {
    app.store.collection('bookings').insert({ slot: i });
  }

  const start = Date.now();
  const res = await app.inject('GET', '/api/equipment?text=drill', undefined, headers);
  const elapsed = Date.now() - start;

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.ok(elapsed < 2000, `expected search to finish under 2000ms, took ${elapsed}ms`);
});

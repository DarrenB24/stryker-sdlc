import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function makeSession(app, role) {
  const user = await app.store.collection('users').insert({
    email: `${role}-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role,
  });
  const session = await startSession(app.store, user.id);
  return { user, cookie: `sid=${session.token}` };
}

async function makeEquipment(app, overrides = {}) {
  return app.store.collection('equipment').insert({
    name: 'Test Oscilloscope',
    category: 'Electronics',
    location: 'Lab A',
    status: 'available',
    calibrationDueDate: '2030-01-01',
    ...overrides,
  });
}

test('FR-009: a retired item is hidden from the default catalog view (GET /api/equipment)', async () => {
  const app = await createApp();
  const { cookie } = await makeSession(app, 'lab_manager');
  const item = await makeEquipment(app);

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, undefined, { cookie });
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const listRes = await app.inject('GET', '/api/equipment', undefined, { cookie });
  assert.equal(listRes.status, 200);
  assert.ok(Array.isArray(listRes.body));
  assert.equal(listRes.body.some((e) => e.id === item.id), false);
});

test('FR-009: a retired item still appears in GET /api/equipment when includeRetired=true, keeping its history retrievable', async () => {
  const app = await createApp();
  const { cookie } = await makeSession(app, 'lab_manager');
  const item = await makeEquipment(app);

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, undefined, { cookie });
  assert.equal(retireRes.status, 200);

  const listRes = await app.inject('GET', '/api/equipment?includeRetired=true', undefined, { cookie });
  assert.equal(listRes.status, 200);
  assert.ok(Array.isArray(listRes.body));
  const found = listRes.body.find((e) => e.id === item.id);
  assert.ok(found, 'retired item should still be retrievable with includeRetired=true');
  assert.equal(found.status, 'retired');
});

test('FR-009: a retired item can no longer be booked', async () => {
  const app = await createApp();
  const { cookie: managerCookie } = await makeSession(app, 'lab_manager');
  const { cookie: researcherCookie } = await makeSession(app, 'researcher');
  const item = await makeEquipment(app, { calibrationDueDate: '2030-01-01' });

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, undefined, { cookie: managerCookie });
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const bookingRes = await app.inject(
    'POST',
    '/api/bookings',
    {
      itemId: item.id,
      startTime: '2027-01-10T09:00',
      endTime: '2027-01-10T09:15',
    },
    { cookie: researcherCookie },
  );

  assert.equal(bookingRes.status, 400);
  assert.equal(bookingRes.body.error, 'Item is not available for booking.');
});

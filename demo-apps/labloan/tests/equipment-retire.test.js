import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { renderRetireSection } from '../public/features/equipment-retire.js';

async function makeUser(store, role) {
  const user = store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: hashPassword('password123'),
  });
  const { cookie } = await startSession(store, user.id);
  return { user, cookie };
}

function makeEquipment(store, overrides = {}) {
  return store.collection('equipment').insert({
    assetTag: 'EQ-001',
    status: 'available',
    ...overrides,
  });
}

// ---------- API tests ----------

test('FR-009: lab manager retires an eligible item with no unended bookings', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
  assert.equal(res.body.id, item.id);
  assert.equal(res.body.assetTag, 'EQ-001');

  const updated = app.store.collection('equipment').get(item.id);
  assert.equal(updated.status, 'retired');
});

test('FR-009: retirement writes an audit entry recording the status change', async () => {
  const app = await createApp();
  const { user, cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store, { status: 'available' });

  await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  const entries = app.store.collection('audit').all({ entityId: item.id, entityType: 'Equipment' });
  assert.ok(entries.length >= 1);
  const entry = entries[entries.length - 1];
  assert.equal(entry.entityType, 'Equipment');
  assert.equal(entry.entityId, item.id);
  assert.equal(entry.field, 'status');
  assert.equal(entry.oldValue, 'available');
  assert.equal(entry.newValue, 'retired');
  assert.equal(entry.actorId, user.id);
});

test('FR-009: refuses to retire an item with an active booking that has not yet ended (future)', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  const future = new Date(Date.now() + 1000 * 60 * 60 * 24);
  app.store.collection('bookings').insert({
    itemId: item.id,
    status: 'active',
    startTime: new Date(Date.now() + 1000 * 60 * 60).toISOString(),
    endTime: future.toISOString(),
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Item has a booking that has not yet ended');

  const unchanged = app.store.collection('equipment').get(item.id);
  assert.equal(unchanged.status, 'available');
});

test('FR-009: refuses to retire an item with a booking currently in progress', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  app.store.collection('bookings').insert({
    itemId: item.id,
    status: 'active',
    startTime: new Date(Date.now() - 1000 * 60 * 60).toISOString(),
    endTime: new Date(Date.now() + 1000 * 60 * 60).toISOString(),
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Item has a booking that has not yet ended');
});

test('FR-009: a booking that has already ended does not block retirement', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  app.store.collection('bookings').insert({
    itemId: item.id,
    status: 'active',
    startTime: new Date(Date.now() - 1000 * 60 * 60 * 2).toISOString(),
    endTime: new Date(Date.now() - 1000 * 60 * 60).toISOString(),
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
});

test('FR-009: a cancelled booking does not block retirement even with a future endTime', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  app.store.collection('bookings').insert({
    itemId: item.id,
    status: 'cancelled',
    startTime: new Date(Date.now() + 1000 * 60 * 60).toISOString(),
    endTime: new Date(Date.now() + 1000 * 60 * 60 * 2).toISOString(),
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
});

test('FR-009: an active booking on a different item does not block retirement', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  const otherItem = makeEquipment(app.store, { assetTag: 'EQ-002' });
  app.store.collection('bookings').insert({
    itemId: otherItem.id,
    status: 'active',
    startTime: new Date(Date.now() + 1000 * 60 * 60).toISOString(),
    endTime: new Date(Date.now() + 1000 * 60 * 60 * 2).toISOString(),
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
});

test('FR-009: an Open maintenance ticket does not block retirement', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  app.store.collection('maintenanceTickets').insert({
    itemId: item.id,
    status: 'Open',
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
});

test('FR-009: an In progress maintenance ticket does not block retirement', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);
  app.store.collection('maintenanceTickets').insert({
    itemId: item.id,
    status: 'In progress',
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'retired');
});

test('FR-009: a non-lab-manager role is refused with 403', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'researcher');
  const item = makeEquipment(app.store);

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 403);
  const unchanged = app.store.collection('equipment').get(item.id);
  assert.equal(unchanged.status, 'available');
});

test('FR-009: a technician role is refused with 403', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'technician');
  const item = makeEquipment(app.store);

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 403);
});

test('FR-009: an unauthenticated request is refused with 401', async () => {
  const app = await createApp();
  const item = makeEquipment(app.store);

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {});

  assert.equal(res.status, 401);
});

test('FR-009: retiring a nonexistent item returns 404', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');

  const res = await app.inject('POST', `/api/equipment/does-not-exist/retire`, {}, { cookie });

  assert.equal(res.status, 404);
});

// FR-009: a retired item is hidden from default catalog views and can no longer be booked.

test('FR-009: a retired item is hidden from the default catalog view (GET /api/equipment)', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const res = await app.inject('GET', '/api/equipment', undefined, { cookie });
  assert.ok(!res.body.some(e => e.id === item.id));
});

test('FR-009: a retired item still appears in GET /api/equipment when includeRetired=true, keeping its history retrievable', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);

  await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  const res = await app.inject('GET', '/api/equipment?includeRetired=true', undefined, { cookie });
  const entry = res.body.find(e => e.id === item.id);
  assert.ok(entry);
  assert.equal(entry.status, 'retired');
});

test('FR-009: a retired item can no longer be booked', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'lab_manager');
  const item = makeEquipment(app.store);

  await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  const res = await app.inject('POST', '/api/bookings', {
    itemId: item.id,
    startTime: '2027-01-04T09:00',
    endTime: '2027-01-04T10:00',
  }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Item is not available for booking.');
});

// ---------- UI tests (pure renderRetireSection) ----------

test('FR-009: renderRetireSection returns empty string for a non-lab-manager role', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'available' };
  for (const role of ['researcher', 'technician', 'auditor']) {
    const result = renderRetireSection(item, { role, confirming: false });
    assert.equal(result, '');
  }
});

test('FR-009: renderRetireSection prompts selection when no item is selected for a lab manager', () => {
  const result = renderRetireSection(null, { role: 'lab_manager', confirming: false });
  assert.match(result, /Select an item in the catalog to retire it\./);
});

test('FR-009: renderRetireSection prompts selection when item is undefined for a lab manager', () => {
  const result = renderRetireSection(undefined, { role: 'lab_manager', confirming: false });
  assert.match(result, /Select an item in the catalog to retire it\./);
});

test('FR-009: renderRetireSection shows retired state and no Retire button for a retired item', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'retired' };
  const result = renderRetireSection(item, { role: 'lab_manager', confirming: false });
  assert.match(result, /This item is retired\./);
  assert.ok(!result.includes('<button class="btn ghost" data-action="retire">Retire</button>'));
});

test('FR-009: renderRetireSection shows the Retire button for an eligible item as lab manager', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'available' };
  const result = renderRetireSection(item, { role: 'lab_manager', confirming: false });
  assert.ok(result.includes('<button class="btn ghost" data-action="retire">Retire</button>'));
});

test('FR-010: renderRetireSection does not show the confirmation dialog before Retire is clicked', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'available' };
  const result = renderRetireSection(item, { role: 'lab_manager', confirming: false });
  assert.ok(!result.includes('<button class="btn danger" data-action="confirm-retire">Confirm</button>'));
  assert.ok(!result.includes('<button class="btn ghost" data-action="cancel-retire">Cancel</button>'));
});

test('FR-010: renderRetireSection shows the confirmation dialog with Confirm/Cancel when confirming', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'available' };
  const result = renderRetireSection(item, { role: 'lab_manager', confirming: true });
  assert.ok(result.includes('Retire EQ-001? It will be hidden from the catalog by default.'));
  assert.ok(result.includes('<button class="btn danger" data-action="confirm-retire">Confirm</button>'));
  assert.ok(result.includes('<button class="btn ghost" data-action="cancel-retire">Cancel</button>'));
});

test('FR-010: dismissing the confirmation (confirming=false again) leaves no retirement markup and item unchanged', () => {
  const item = { id: '1', assetTag: 'EQ-001', status: 'available' };
  const confirmingView = renderRetireSection(item, { role: 'lab_manager', confirming: true });
  assert.ok(confirmingView.includes('<button class="btn danger" data-action="confirm-retire">Confirm</button>'));

  const afterCancel = renderRetireSection(item, { role: 'lab_manager', confirming: false });
  assert.ok(!afterCancel.includes('<button class="btn danger" data-action="confirm-retire">Confirm</button>'));
  assert.ok(afterCancel.includes('<button class="btn ghost" data-action="retire">Retire</button>'));
});

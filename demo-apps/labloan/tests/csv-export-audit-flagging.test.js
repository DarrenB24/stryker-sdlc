import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { updateBookingFlagsForItem } from '../routes/booking-flagging.js';

function toRequestCookie(setCookieHeader) {
  return String(setCookieHeader).split(';')[0];
}

async function setupLabManager() {
  const app = await createApp();
  const store = app.store;
  const user = store.collection('users').insert({
    email: `lab-manager-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`,
    role: 'lab_manager',
  });
  const { cookie } = await startSession(store, user.id);
  const headers = { cookie: toRequestCookie(cookie) };
  return { app, store, user, headers };
}

function insertEquipmentAndActiveBooking(store, equipmentId, endTimeIso) {
  const equipment = equipmentId
    ? store.collection('equipment').get(equipmentId)
    : store.collection('equipment').insert({ name: 'Oscilloscope', status: 'Available' });

  const booking = store.collection('bookings').insert({
    equipmentId: equipment.id,
    itemId: equipment.id,
    status: 'active',
    flagged: false,
    flagReason: '',
    startTime: '2026-06-01T09:00:00.000Z',
    endTime: endTimeIso,
  });

  return { equipment, booking };
}

test('FR-023: a booking flag change audited via updateBookingFlagsForItem records the acting user, the same way as other changes', async () => {
  const { app, store, user, headers } = await setupLabManager();

  const newDueDate = '2025-02-04';
  const { equipment, booking } = insertEquipmentAndActiveBooking(
    store,
    undefined,
    '2026-06-01T10:00:00.000Z'
  );

  updateBookingFlagsForItem(store, equipment.id, newDueDate, user.id);

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.status, 200);
  const rows = Array.isArray(res.body) ? res.body : res.body.rows;
  const row = rows.find((r) => r.entityType === 'Booking' && r.entityId === booking.id);
  assert.ok(row, 'expected an audit row for the booking');
  assert.equal(row.userId, user.id);
});

test('FR-023: a booking flag change audited via updateBookingFlagsForItem with no actorId still records userId: null', async () => {
  const { app, store, headers } = await setupLabManager();

  const newDueDate = '2025-02-04';
  const { equipment, booking } = insertEquipmentAndActiveBooking(
    store,
    undefined,
    '2026-06-01T10:00:00.000Z'
  );

  updateBookingFlagsForItem(store, equipment.id, newDueDate);

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.status, 200);
  const rows = Array.isArray(res.body) ? res.body : res.body.rows;
  const row = rows.find((r) => r.entityType === 'Booking' && r.entityId === booking.id);
  assert.ok(row, 'expected an audit row for the booking');
  assert.equal(row.userId, null);
});

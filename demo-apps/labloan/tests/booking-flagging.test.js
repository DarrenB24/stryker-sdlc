import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../lib/store.js';
import bookingFlagging, { updateBookingFlagsForItem } from '../routes/booking-flagging.js';

const FLAG_REASON = "This item's calibration due date no longer covers this booking";

function seedEquipment(store, overrides = {}) {
  return store.collection('equipment').insert({
    name: 'Centrifuge A',
    status: 'available',
    ...overrides,
  });
}

function seedBooking(store, overrides = {}) {
  return store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'user-1',
    startTime: '2026-01-01T09:00:00.000Z',
    endTime: '2026-01-10T09:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
    ...overrides,
  });
}

test('register is a no-op that satisfies the auto-loader contract', () => {
  assert.equal(typeof bookingFlagging, 'function');
  const router = {};
  const store = createStore();
  const result = bookingFlagging(router, store);
  assert.equal(result, undefined);
  assert.deepEqual(router, {});
});

test('FR-018: flags an active booking whose endTime is now after the new due date', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const booking = seedBooking(store, {
    itemId: equipment.id,
    endTime: '2026-02-01T09:00:00.000Z',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-01-15T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, true);
  assert.equal(updated.flagReason, FLAG_REASON);

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 1);
});

test('FR-018: leaves an already-flagged booking alone and writes no duplicate audit entry', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const booking = seedBooking(store, {
    itemId: equipment.id,
    endTime: '2026-02-01T09:00:00.000Z',
    flagged: true,
    flagReason: FLAG_REASON,
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-01-15T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, true);
  assert.equal(updated.flagReason, FLAG_REASON);

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 0);
});

test('FR-018: clears the flag on a previously flagged booking whose slot is now covered', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const booking = seedBooking(store, {
    itemId: equipment.id,
    endTime: '2026-01-05T09:00:00.000Z',
    flagged: true,
    flagReason: FLAG_REASON,
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-02-01T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, false);
  assert.equal(updated.flagReason, '');

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 1);
});

test('FR-018: a booking already unflagged and already covered is left untouched with no audit entry', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const booking = seedBooking(store, {
    itemId: equipment.id,
    endTime: '2026-01-05T09:00:00.000Z',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-02-01T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, false);
  assert.equal(updated.flagReason, '');

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 0);
});

test('FR-018: a booking exactly at the new due date (endTime equal) is treated as covered', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const dueDate = '2026-01-15T00:00:00.000Z';
  const booking = seedBooking(store, {
    itemId: equipment.id,
    endTime: dueDate,
    flagged: true,
    flagReason: FLAG_REASON,
  });

  updateBookingFlagsForItem(store, equipment.id, dueDate);

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, false);
  assert.equal(updated.flagReason, '');

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 1);
});

test('FR-018: cancelled bookings for the item are never read, updated or audited', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const booking = seedBooking(store, {
    itemId: equipment.id,
    status: 'cancelled',
    endTime: '2026-02-01T09:00:00.000Z',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-01-15T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, false);
  assert.equal(updated.flagReason, '');

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 0);
});

test('FR-018: bookings for a different item are never touched', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  const otherEquipment = seedEquipment(store, { name: 'Other Item' });
  const booking = seedBooking(store, {
    itemId: otherEquipment.id,
    endTime: '2026-02-01T09:00:00.000Z',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2026-01-15T00:00:00.000Z');

  const updated = store.collection('bookings').get(booking.id);
  assert.equal(updated.flagged, false);
  assert.equal(updated.flagReason, '');

  const auditEntries = store.collection('audit').all({ entityType: 'Booking', entityId: booking.id });
  assert.equal(auditEntries.length, 0);
});

test('FR-018: updateBookingFlagsForItem returns undefined', () => {
  const store = createStore();
  const equipment = seedEquipment(store);
  seedBooking(store, { itemId: equipment.id });

  const result = updateBookingFlagsForItem(store, equipment.id, '2026-01-15T00:00:00.000Z');
  assert.equal(result, undefined);
});

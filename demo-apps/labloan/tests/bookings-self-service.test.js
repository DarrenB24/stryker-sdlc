import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { formatInTimeZone } from '../routes/bookings-self-service.js';
import { renderMyBookings } from '../public/features/bookings-self-service-my-bookings.js';
import { renderDayBookings } from '../public/features/bookings-self-service-catalog.js';

let sessionCounter = 0;

function login(store, userId) {
  const token = 'tok-' + (sessionCounter += 1);
  store.collection('sessions').insert({
    token,
    userId,
    expiresAt: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(),
  });
  return { cookie: 'sid=' + token };
}

async function setup() {
  const app = await createApp();
  const store = app.store;
  return { app, store };
}

// ---------------------------------------------------------------------------
// formatInTimeZone (pure helper)
// ---------------------------------------------------------------------------

test('FR-014: formatInTimeZone converts a UTC ISO timestamp to the site timezone', () => {
  assert.equal(formatInTimeZone('2026-01-15T14:00:00.000Z'), '2026-01-15 09:00');
});

// ---------------------------------------------------------------------------
// POST /api/bookings/:id/cancel
// ---------------------------------------------------------------------------

test('FR-012: cancels a caller\'s own booking that has not yet started', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'a@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-001' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'cancelled');
  assert.equal(res.body.cancelledBy, caller.id);
});

test('FR-012: refuses to cancel a booking that has already started', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'b@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-002' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() - 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Booking has already started');
  const stillStored = store.collection('bookings').get(booking.id);
  assert.equal(stillStored.status, 'active');
});

test('FR-012: refuses to cancel a booking belonging to another user', async () => {
  const { app, store } = await setup();
  const owner = store.collection('users').insert({ email: 'owner@example.com' });
  const other = store.collection('users').insert({ email: 'other@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-003' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: owner.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, other.id);

  const res = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });

  assert.equal(res.status, 403);
  const stillStored = store.collection('bookings').get(booking.id);
  assert.equal(stillStored.status, 'active');
});

test('FR-012: returns 404 when cancelling a booking that does not exist', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'c@example.com' });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('POST', '/api/bookings/does-not-exist/cancel', null, { cookie });

  assert.equal(res.status, 404);
});

test('FR-012: cancelling a booking requires the caller to be signed in', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'd@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-004' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, {});

  assert.equal(res.status, 401);
});

test('FR-012: a cancelled booking is retained (never removed) and stays retrievable', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'e@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-005' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });
  assert.equal(res.status, 200);

  const stillStored = store.collection('bookings').get(booking.id);
  assert.ok(stillStored, 'the booking record must still exist after cancellation');
  assert.equal(stillStored.status, 'cancelled');
});

test('FR-012: cancelling a booking writes an audit entry', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'f@example.com' });
  const item = store.collection('equipment').insert({ name: 'Microscope', assetTag: 'AT-006' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, caller.id);

  await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });

  const entries = store.collection('audit').all({ entityId: booking.id });
  assert.ok(entries.length >= 1, 'expected at least one audit entry for the cancelled booking');
  const entry = entries[0];
  assert.equal(entry.actorId, caller.id);
  assert.equal(entry.entityType, 'booking');
  assert.equal(entry.action, 'cancel');
});

// ---------------------------------------------------------------------------
// GET /api/bookings/mine
// ---------------------------------------------------------------------------

test('FR-014: requires the caller to be signed in to view their bookings', async () => {
  const { app } = await setup();
  const res = await app.inject('GET', '/api/bookings/mine', null, {});
  assert.equal(res.status, 401);
});

test('FR-014: returns only the caller\'s own upcoming and past bookings', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'g@example.com' });
  const otherUser = store.collection('users').insert({ email: 'h@example.com' });
  const item = store.collection('equipment').insert({ name: 'Centrifuge', assetTag: 'AT-007' });

  const upcoming = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const endedActive = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() - 3 * 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const cancelledFuture = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 3 * 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 4 * 60 * 60 * 1000).toISOString(),
    status: 'cancelled',
    cancelledBy: caller.id,
    flagged: false,
    flagReason: '',
  });
  const othersBooking = store.collection('bookings').insert({
    itemId: item.id,
    userId: otherUser.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  const { cookie } = login(store, caller.id);
  const res = await app.inject('GET', '/api/bookings/mine', null, { cookie });

  assert.equal(res.status, 200);
  const upcomingIds = res.body.upcoming.map((b) => b.id);
  const pastIds = res.body.past.map((b) => b.id);

  assert.deepEqual(upcomingIds, [upcoming.id]);
  assert.ok(pastIds.includes(endedActive.id));
  assert.ok(pastIds.includes(cancelledFuture.id));
  assert.ok(!upcomingIds.includes(othersBooking.id));
  assert.ok(!pastIds.includes(othersBooking.id));
});

test('FR-014: orders upcoming bookings ascending by start time', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'i@example.com' });
  const item = store.collection('equipment').insert({ name: 'Centrifuge', assetTag: 'AT-008' });

  const later = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 5 * 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 6 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const sooner = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  const { cookie } = login(store, caller.id);
  const res = await app.inject('GET', '/api/bookings/mine', null, { cookie });

  assert.deepEqual(res.body.upcoming.map((b) => b.id), [sooner.id, later.id]);
});

test('FR-014: bookings/mine entries include item name/assetTag, timezone display and flag info', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'j@example.com' });
  const item = store.collection('equipment').insert({ name: 'Spectrometer', assetTag: 'AT-009' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: '2026-01-15T14:00:00.000Z',
    endTime: '2026-01-15T16:00:00.000Z',
    status: 'active',
    flagged: true,
    flagReason: 'Double-booked window',
  });

  const { cookie } = login(store, caller.id);
  const res = await app.inject('GET', '/api/bookings/mine', null, { cookie });

  assert.equal(res.status, 200);
  const found = [...res.body.upcoming, ...res.body.past].find((b) => b.id === booking.id);
  assert.ok(found, 'expected the seeded booking to be present');
  assert.deepEqual(
    Object.keys(found).sort(),
    [
      'id', 'itemId', 'itemName', 'assetTag', 'startTime', 'endTime',
      'startDisplay', 'endDisplay', 'status', 'flagged', 'flagReason', 'cancelledBy', 'cancelReason',
    ].sort()
  );
  assert.equal(found.itemName, 'Spectrometer');
  assert.equal(found.assetTag, 'AT-009');
  assert.equal(found.startDisplay, '2026-01-15 09:00');
  assert.equal(found.endDisplay, '2026-01-15 11:00');
  assert.equal(found.flagged, true);
  assert.equal(found.flagReason, 'Double-booked window');
});

test('FR-012: a cancelled booking still shows up via GET /api/bookings/mine in the past list', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'k@example.com' });
  const item = store.collection('equipment').insert({ name: 'Autoclave', assetTag: 'AT-010' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
    endTime: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const { cookie } = login(store, caller.id);

  const cancelRes = await app.inject('POST', `/api/bookings/${booking.id}/cancel`, null, { cookie });
  assert.equal(cancelRes.status, 200);

  const mineRes = await app.inject('GET', '/api/bookings/mine', null, { cookie });
  const upcomingIds = mineRes.body.upcoming.map((b) => b.id);
  const pastIds = mineRes.body.past.map((b) => b.id);

  assert.ok(!upcomingIds.includes(booking.id));
  assert.ok(pastIds.includes(booking.id));
  const found = mineRes.body.past.find((b) => b.id === booking.id);
  assert.equal(found.status, 'cancelled');
  assert.equal(found.cancelledBy, caller.id);
});

// ---------------------------------------------------------------------------
// GET /api/equipment/:id/bookings?date=
// ---------------------------------------------------------------------------

test('FR-014: requires any signed-in user to view an item\'s bookings for a day', async () => {
  const { app, store } = await setup();
  const item = store.collection('equipment').insert({ name: 'Balance', assetTag: 'AT-011' });
  const res = await app.inject('GET', `/api/equipment/${item.id}/bookings?date=2026-01-15`, null, {});
  assert.equal(res.status, 401);
});

test('FR-014: returns 400 when the date query parameter is missing', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'l@example.com' });
  const item = store.collection('equipment').insert({ name: 'Balance', assetTag: 'AT-012' });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('GET', `/api/equipment/${item.id}/bookings`, null, { cookie });

  assert.equal(res.status, 400);
});

test('FR-014: returns 404 when the equipment item does not exist', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'm@example.com' });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('GET', '/api/equipment/does-not-exist/bookings?date=2026-01-15', null, { cookie });

  assert.equal(res.status, 404);
});

test('FR-014: returns an item\'s bookings for the chosen day, matched in the site timezone, as a bare array', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'booker@example.com' });
  const viewer = store.collection('users').insert({ email: 'viewer@example.com' });
  const item = store.collection('equipment').insert({ name: 'Incubator', assetTag: 'AT-013' });
  const otherItem = store.collection('equipment').insert({ name: 'Freezer', assetTag: 'AT-014' });

  // 14:00Z on the 15th is 09:00 local on the 15th (EST, UTC-5)
  const matchesDay15 = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: '2026-01-15T14:00:00.000Z',
    endTime: '2026-01-15T16:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  // 02:00Z on the 15th is 21:00 local on the 14th (EST, UTC-5) - crosses midnight
  const matchesDay14 = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: '2026-01-15T02:00:00.000Z',
    endTime: '2026-01-15T03:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
  });
  const differentItem = store.collection('bookings').insert({
    itemId: otherItem.id,
    userId: caller.id,
    startTime: '2026-01-15T14:00:00.000Z',
    endTime: '2026-01-15T16:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  const { cookie } = login(store, viewer.id);

  const resDay15 = await app.inject('GET', `/api/equipment/${item.id}/bookings?date=2026-01-15`, null, { cookie });
  assert.equal(resDay15.status, 200);
  assert.ok(Array.isArray(resDay15.body));
  assert.deepEqual(resDay15.body.map((b) => b.id), [matchesDay15.id]);
  assert.equal(resDay15.body[0].bookerEmail, 'booker@example.com');
  assert.equal(resDay15.body[0].startDisplay, '2026-01-15 09:00');

  const resDay14 = await app.inject('GET', `/api/equipment/${item.id}/bookings?date=2026-01-14`, null, { cookie });
  assert.equal(resDay14.status, 200);
  assert.deepEqual(resDay14.body.map((b) => b.id), [matchesDay14.id]);

  const otherItemIds = resDay15.body.map((b) => b.id).concat(resDay14.body.map((b) => b.id));
  assert.ok(!otherItemIds.includes(differentItem.id));
});

test('FR-014: a flagged booking shown in the day view includes its flag info', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'flagged-booker@example.com' });
  const item = store.collection('equipment').insert({ name: 'Incubator', assetTag: 'AT-015' });
  const booking = store.collection('bookings').insert({
    itemId: item.id,
    userId: caller.id,
    startTime: '2026-02-01T14:00:00.000Z',
    endTime: '2026-02-01T16:00:00.000Z',
    status: 'active',
    flagged: true,
    flagReason: 'Conflicting reservation',
  });
  const { cookie } = login(store, caller.id);

  const res = await app.inject('GET', `/api/equipment/${item.id}/bookings?date=2026-02-01`, null, { cookie });

  assert.equal(res.status, 200);
  const found = res.body.find((b) => b.id === booking.id);
  assert.ok(found);
  assert.equal(found.flagged, true);
  assert.equal(found.flagReason, 'Conflicting reservation');
});

test('NFR: GET /api/equipment/:id/bookings responds within 2 seconds at 500-item/10,000-booking scale', async () => {
  const { app, store } = await setup();
  const caller = store.collection('users').insert({ email: 'scale@example.com' });
  const targetDate = '2026-02-01';
  let targetItemId;
  let expectedCount = 0;

  for (let i = 0; i < 500; i += 1) {
    const item = store.collection('equipment').insert({ name: `Item ${i}`, assetTag: `AT-SCALE-${i}` });
    if (i === 250) targetItemId = item.id;
    for (let j = 0; j < 20; j += 1) {
      const isTargetDay = i === 250 && j < 5;
      const day = isTargetDay ? targetDate : '2026-03-15';
      const booking = store.collection('bookings').insert({
        itemId: item.id,
        userId: caller.id,
        startTime: `${day}T14:00:00.000Z`,
        endTime: `${day}T15:00:00.000Z`,
        status: 'active',
        flagged: false,
        flagReason: '',
      });
      if (isTargetDay) expectedCount += 1;
      void booking;
    }
  }

  const { cookie } = login(store, caller.id);

  const start = Date.now();
  const res = await app.inject('GET', `/api/equipment/${targetItemId}/bookings?date=${targetDate}`, null, { cookie });
  const elapsed = Date.now() - start;

  assert.equal(res.status, 200);
  assert.equal(res.body.length, expectedCount);
  assert.ok(elapsed < 2000, `expected response within 2000ms, took ${elapsed}ms`);
});

// ---------------------------------------------------------------------------
// renderMyBookings (UI)
// ---------------------------------------------------------------------------

test('FR-014: renderMyBookings shows the empty state for no upcoming bookings', () => {
  const out = renderMyBookings({ upcoming: [], past: [{ id: '1', itemName: 'X', assetTag: 'AT-1', startDisplay: 's', endDisplay: 'e', status: 'cancelled' }] });
  assert.ok(out.includes('<p class="empty">No upcoming bookings — browse the catalog to book equipment</p>'));
});

test('FR-014: renderMyBookings shows the empty state for no past bookings', () => {
  const out = renderMyBookings({ upcoming: [{ id: '1', itemName: 'X', assetTag: 'AT-1', startDisplay: 's', endDisplay: 'e', flagged: false }], past: [] });
  assert.ok(out.includes('<p class="empty">No past bookings yet</p>'));
});

test('FR-014: renderMyBookings shows both empty states when there are no bookings at all', () => {
  const out = renderMyBookings({ upcoming: [], past: [] });
  assert.ok(out.includes('<h2>Upcoming bookings</h2>'));
  assert.ok(out.includes('<h2>Past bookings</h2>'));
  assert.ok(out.includes('No upcoming bookings — browse the catalog to book equipment'));
  assert.ok(out.includes('No past bookings yet'));
});

test('FR-014: renderMyBookings renders a flagged upcoming booking with its reason', () => {
  const out = renderMyBookings({
    upcoming: [{
      id: 'b1', itemName: 'Microscope', assetTag: 'AT-001',
      startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      flagged: true, flagReason: 'Double-booked window',
    }],
    past: [],
  });
  assert.ok(out.includes('Microscope (AT-001)'));
  assert.ok(out.includes('2026-01-15 09:00'));
  assert.ok(out.includes('2026-01-15 11:00'));
  assert.ok(out.includes('<span class="badge amber">Flagged</span>'));
  assert.ok(out.includes('Double-booked window'));
});

test('FR-012: renderMyBookings renders an Active badge and a Cancel button for an unflagged upcoming booking', () => {
  const out = renderMyBookings({
    upcoming: [{
      id: 'b2', itemName: 'Centrifuge', assetTag: 'AT-002',
      startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      flagged: false,
    }],
    past: [],
  });
  assert.ok(out.includes('<span class="badge green">Active</span>'));
  assert.ok(out.includes('<button type="button" class="btn ghost" data-cancel-id="b2">Cancel</button>'));
});

test('FR-014: renderMyBookings renders Cancelled outcome for a cancelled past booking', () => {
  const out = renderMyBookings({
    upcoming: [],
    past: [{
      id: 'b3', itemName: 'Balance', assetTag: 'AT-003',
      startDisplay: '2026-01-10 09:00', endDisplay: '2026-01-10 11:00',
      status: 'cancelled',
    }],
  });
  assert.ok(out.includes('Balance (AT-003)'));
  assert.ok(out.includes('<span class="badge red">Cancelled</span>'));
});

test('FR-014: renderMyBookings renders Completed outcome for a non-cancelled past booking', () => {
  const out = renderMyBookings({
    upcoming: [],
    past: [{
      id: 'b4', itemName: 'Freezer', assetTag: 'AT-004',
      startDisplay: '2026-01-10 09:00', endDisplay: '2026-01-10 11:00',
      status: 'active',
    }],
  });
  assert.ok(out.includes('<span class="badge green">Completed</span>'));
});

// ---------------------------------------------------------------------------
// renderDayBookings (UI)
// ---------------------------------------------------------------------------

test('FR-014: renderDayBookings shows the date input and view day button', () => {
  const out = renderDayBookings({ date: '2026-01-15', bookings: [] });
  assert.ok(out.includes('<input type="date" name="date" value="2026-01-15"'));
  assert.ok(out.includes('<button type="submit">View day</button>'));
});

test('FR-014: renderDayBookings shows the empty state when there are no bookings that day', () => {
  const out = renderDayBookings({ date: '2026-01-15', bookings: [] });
  assert.ok(out.includes('<p class="empty">No bookings for this item on the chosen day</p>'));
});

test('FR-014: renderDayBookings renders bookings with start/end, booker and status', () => {
  const out = renderDayBookings({
    date: '2026-01-15',
    bookings: [{
      id: 'd1', startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      bookerEmail: 'alice@example.com', status: 'active', flagged: false,
    }],
  });
  assert.ok(out.includes('2026-01-15 09:00'));
  assert.ok(out.includes('2026-01-15 11:00'));
  assert.ok(out.includes('alice@example.com'));
  assert.ok(out.includes('<span class="badge green">Active</span>'));
});

test('FR-014: renderDayBookings shows a Cancelled status badge for a cancelled booking', () => {
  const out = renderDayBookings({
    date: '2026-01-15',
    bookings: [{
      id: 'd2', startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      bookerEmail: 'bob@example.com', status: 'cancelled', flagged: false,
    }],
  });
  assert.ok(out.includes('<span class="badge red">Cancelled</span>'));
});

test('FR-014: renderDayBookings shows a Flagged badge only for flagged bookings', () => {
  const flaggedOut = renderDayBookings({
    date: '2026-01-15',
    bookings: [{
      id: 'd3', startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      bookerEmail: 'carol@example.com', status: 'active', flagged: true,
    }],
  });
  assert.ok(flaggedOut.includes('<span class="badge amber">Flagged</span>'));

  const unflaggedOut = renderDayBookings({
    date: '2026-01-15',
    bookings: [{
      id: 'd4', startDisplay: '2026-01-15 09:00', endDisplay: '2026-01-15 11:00',
      bookerEmail: 'dave@example.com', status: 'active', flagged: false,
    }],
  });
  assert.ok(!unflaggedOut.includes('<span class="badge amber">Flagged</span>'));
});

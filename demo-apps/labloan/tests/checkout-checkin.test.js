import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { renderCheckoutSection, renderCheckinForm } from '../public/features/checkout-checkin.js';

let userCounter = 0;

async function makeUser(store, role) {
  userCounter += 1;
  const user = store.collection('users').insert({
    email: `user${userCounter}@example.com`,
    role,
    passwordHash: hashPassword('password123'),
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const { cookie } = startSession(store, user.id);
  const cookieHeader = cookie.split(';')[0];
  return { user, cookieHeader };
}

function futureIso(ms) {
  return new Date(Date.now() + ms).toISOString();
}

function pastIso(ms) {
  return new Date(Date.now() - ms).toISOString();
}

// ---------------------------------------------------------------------------
// FR-016: checkout
// ---------------------------------------------------------------------------

test('FR-016: active booking in window with calibration not overdue checks out the item', async () => {
  const app = await createApp();
  const store = app.store;
  const { user: technician, cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
    bookerId: technician.id,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'in_use');
  assert.equal(res.body.checkedOutBookingId, booking.id);

  const auditEntries = store.collection('audit').all({ entityType: 'Equipment', entityId: equipment.id });
  assert.ok(auditEntries.some((entry) => entry.action === 'checkout'));
});

test('FR-016: checkout before the booking window refuses the request', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: futureIso(1000 * 60 * 60),
    endTime: futureIso(1000 * 60 * 120),
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "Checkout is only allowed during the booking's time window");
});

test('FR-016: checkout after the booking window refuses the request', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 120),
    endTime: pastIso(1000 * 60 * 60),
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "Checkout is only allowed during the booking's time window");
});

test('FR-016: checkout with overdue calibration refuses the request', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: pastIso(1000 * 60 * 60 * 24),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "Item's calibration is overdue");
});

test('FR-016: checking out a cancelled booking refuses the request', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'cancelled',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Booking is not active');
});

test('FR-016: a non-technician cannot check out an item', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'researcher');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/checkout`, {}, { cookie: cookieHeader });

  assert.equal(res.status, 403);
});

test('FR-016: checking out a booking that does not exist returns 404', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const res = await app.inject('POST', '/api/bookings/does-not-exist/checkout', {}, { cookie: cookieHeader });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Booking not found');
});

// ---------------------------------------------------------------------------
// FR-017: check-in
// ---------------------------------------------------------------------------

test('FR-017: checking in with condition OK sets the item Available', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'in_use',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: 'some-booking-id',
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/checkin`,
    { condition: 'OK' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'available');
  assert.equal(res.body.checkedOutBookingId, null);
  assert.equal('maintenanceTicketId' in res.body, false);
});

test('FR-017: checking in with condition Damaged sets the item Out of service and opens a maintenance ticket', async () => {
  const app = await createApp();
  const store = app.store;
  const { user: technician, cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'in_use',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: 'some-booking-id',
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/checkin`,
    { condition: 'Damaged' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'out_of_service');
  assert.equal(res.body.checkedOutBookingId, null);
  assert.ok(res.body.maintenanceTicketId);

  const ticket = store.collection('maintenanceTickets').get(res.body.maintenanceTicketId);
  assert.ok(ticket);
  assert.equal(ticket.itemId, equipment.id);
  assert.equal(ticket.status, 'open');
  assert.equal(ticket.reportedBy, technician.id);
  assert.equal(ticket.description, '');
});

test("FR-017: check-in with a condition other than OK or Damaged refuses the request naming the field", async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'in_use',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: 'some-booking-id',
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/checkin`,
    { condition: 'Fine' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "condition must be 'OK' or 'Damaged'");
});

test('FR-017: checking in an item that is not currently In use refuses the request', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'technician');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'available',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: null,
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/checkin`,
    { condition: 'OK' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Item is not currently In use');
});

test('FR-017: a non-technician cannot check in an item', async () => {
  const app = await createApp();
  const store = app.store;
  const { cookieHeader } = await makeUser(store, 'researcher');

  const equipment = store.collection('equipment').insert({
    name: 'Microscope',
    status: 'in_use',
    calibrationDueDate: futureIso(1000 * 60 * 60 * 24 * 30),
    checkedOutBookingId: 'some-booking-id',
  });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    status: 'active',
    startTime: pastIso(1000 * 60 * 10),
    endTime: futureIso(1000 * 60 * 10),
  });

  const res = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/checkin`,
    { condition: 'OK' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 403);
});

// ---------------------------------------------------------------------------
// UI: renderCheckoutSection
// ---------------------------------------------------------------------------

test('FR-016: renderCheckoutSection shows an empty-state hint when no booking is selected', () => {
  const markupNull = renderCheckoutSection(null);
  assert.match(markupNull, /class="card"/);
  assert.ok(markupNull.includes('Select an active booking to check it out.'));

  const markupUndefined = renderCheckoutSection(undefined);
  assert.match(markupUndefined, /class="card"/);
  assert.ok(markupUndefined.includes('Select an active booking to check it out.'));
});

test('FR-016: renderCheckoutSection shows a message when the selected booking cannot be checked out', () => {
  const markup = renderCheckoutSection({ id: 'b1', status: 'cancelled', startTime: '', endTime: '' });
  assert.match(markup, /class="card"/);
  assert.ok(markup.includes('This booking cannot be checked out.'));
});

test('FR-016: renderCheckoutSection renders a Check out action for an active booking', () => {
  const markup = renderCheckoutSection({ id: 'b1', status: 'active', startTime: '', endTime: '' });
  assert.match(markup, /class="card"/);
  assert.match(markup, /<button/);
  assert.ok(markup.includes('data-action="checkout"'));
  assert.ok(markup.includes('data-id="b1"'));
  assert.ok(markup.includes('Check out'));
});

// ---------------------------------------------------------------------------
// UI: renderCheckinForm
// ---------------------------------------------------------------------------

test('FR-017: renderCheckinForm shows a message when there is no checked-out item', () => {
  const markupNull = renderCheckinForm(null);
  assert.match(markupNull, /class="card"/);
  assert.ok(markupNull.includes('Item is not currently In use.'));

  const markupAvailable = renderCheckinForm({ id: 'e1', status: 'available' });
  assert.match(markupAvailable, /class="card"/);
  assert.ok(markupAvailable.includes('Item is not currently In use.'));
});

test('FR-017: renderCheckinForm renders the condition form for an item that is In use', () => {
  const markup = renderCheckinForm({ id: 'e1', status: 'in_use' });
  assert.match(markup, /class="card"/);
  assert.match(markup, /<select name="condition"/);
  assert.ok(markup.includes('<option value="OK">OK</option>'));
  assert.ok(markup.includes('<option value="Damaged">Damaged</option>'));
  assert.match(markup, /<button type="submit"/);
  assert.ok(markup.includes('Confirm check-in'));
});

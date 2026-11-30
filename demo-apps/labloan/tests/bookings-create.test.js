import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { renderBookForm } from '../public/features/bookings-create.js';

function makeEquipment(app, overrides = {}) {
  return app.store.collection('equipment').insert({
    assetTag: 'EQ-001',
    name: 'Microscope',
    category: 'Imaging',
    location: 'Room 1',
    calibrationIntervalDays: 365,
    lastCalibrationDate: '2026-01-01',
    calibrationDueDate: '2026-12-31',
    status: 'available',
    ...overrides,
  });
}

async function makeUser(app, role, overrides = {}) {
  const user = app.store.collection('users').insert({
    email: overrides.email || `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role,
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const { cookie } = startSession(app.store, user.id);
  return { user, cookie };
}

test('FR-011: creates a booking for an available item within all limits', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2026-12-31' });
  const { user, cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T17:00' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.booking.itemId, item.id);
  assert.equal(res.body.booking.userId, user.id);
  assert.equal(res.body.booking.status, 'active');
  assert.equal(res.body.booking.flagged, false);
  assert.equal(res.body.booking.startTime, '2026-11-25T14:00:00.000Z');
  assert.equal(res.body.booking.endTime, '2026-11-25T22:00:00.000Z');
  assert.ok(res.body.booking.id);

  const audits = app.store.collection('audit').all({ entityType: 'booking', action: 'create' });
  assert.equal(audits.length, 1);
});

test('FR-011: refuses booking an item that is not available', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { status: 'maintenance' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Item is not available for booking.');
});

test('FR-011: refuses an itemId that does not exist', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: 'does-not-exist', startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'itemId not found');
});

test('FR-011: refuses a new slot that overlaps an existing active booking', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { user, cookie } = await makeUser(app, 'researcher');

  app.store.collection('bookings').insert({
    itemId: item.id,
    userId: user.id,
    startTime: '2026-11-25T14:00:00.000Z',
    endTime: '2026-11-25T15:00:00.000Z',
    status: 'active',
    cancelledBy: null,
    cancelReason: null,
    flagged: false,
    flagReason: null,
  });

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:30', endTime: '2026-11-25T10:30' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This slot overlaps an existing booking for this item.');
});

test('FR-011: accepts a booking that starts exactly when another ends (back-to-back boundary)', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { user, cookie } = await makeUser(app, 'researcher');

  app.store.collection('bookings').insert({
    itemId: item.id,
    userId: user.id,
    startTime: '2026-11-25T14:00:00.000Z',
    endTime: '2026-11-25T15:00:00.000Z',
    status: 'active',
    cancelledBy: null,
    cancelReason: null,
    flagged: false,
    flagReason: null,
  });

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T10:00', endTime: '2026-11-25T11:00' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.booking.status, 'active');
});

test('FR-011: refuses a startTime not on a 15-minute boundary, naming the field', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:05', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'startTime must be on a 15-minute boundary');
});

test('FR-011: refuses an endTime not on a 15-minute boundary, naming the field', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:05' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'endTime must be on a 15-minute boundary');
});

test('FR-011: refuses when endTime is not after startTime', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T10:00', endTime: '2026-11-25T09:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'endTime must be after startTime');
});

test("FR-011: refuses a slot that ends after the item's calibration due date", async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2026-11-20' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "This slot ends after the item's calibration due date");
});

test('FR-011: stores a booking as the matching UTC instant', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'technician');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.booking.startTime, '2026-11-25T14:00:00.000Z');
  assert.equal(res.body.booking.endTime, '2026-11-25T15:00:00.000Z');
});

test('FR-011: stores 09:00 local time on 2026-01-15 in America/Detroit as 14:00 UTC', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'technician');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-01-15T09:00', endTime: '2026-01-15T10:00' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.booking.startTime, '2026-01-15T14:00:00.000Z');
});

test('FR-011: refuses a researcher booking that exceeds 8 hours via the shared limits module', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T17:15' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot exceed 8 hours.');
});

test('FR-011: refuses a researcher who already holds 3 unended bookings via the shared limits module', async () => {
  const app = await createApp();
  const item = makeEquipment(app, { calibrationDueDate: '2027-01-01' });
  const { user, cookie } = await makeUser(app, 'researcher');

  for (let i = 0; i < 3; i++) {
    app.store.collection('bookings').insert({
      itemId: item.id,
      userId: user.id,
      startTime: '2030-01-01T00:00:00.000Z',
      endTime: '2030-01-01T01:00:00.000Z',
      status: 'active',
      cancelledBy: null,
      cancelReason: null,
      flagged: false,
      flagReason: null,
    });
  }

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-26T09:00', endTime: '2026-11-26T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researchers may not hold more than 3 bookings that have not yet ended.');
});

test('FR-011: refuses a booking request when not signed in', async () => {
  const app = await createApp();
  const item = makeEquipment(app);

  const res = await app.inject('POST', '/api/bookings', {
    itemId: item.id,
    startTime: '2026-11-25T09:00',
    endTime: '2026-11-25T10:00',
  });

  assert.equal(res.status, 401);
});

test('FR-011: refuses a booking request from an auditor', async () => {
  const app = await createApp();
  const item = makeEquipment(app);
  const { cookie } = await makeUser(app, 'auditor');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
});

test('FR-011: refuses a booking request missing a required field', async () => {
  const app = await createApp();
  const item = makeEquipment(app);
  const { cookie } = await makeUser(app, 'researcher');

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { startTime: '2026-11-25T09:00', endTime: '2026-11-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: itemId');
});

test('FR-011 UI: renderBookForm renders the booking form with no errors by default', () => {
  const markup = renderBookForm({ itemId: 'item-1' });

  assert.ok(markup.includes('<form data-book-form>'));
  assert.ok(markup.includes('<input type="hidden" name="itemId" value="item-1">'));
  assert.ok(markup.includes('Start time (America/Detroit)'));
  assert.ok(markup.includes('<input type="datetime-local" name="startTime" required>'));
  assert.ok(markup.includes('End time (America/Detroit)'));
  assert.ok(markup.includes('<input type="datetime-local" name="endTime" required>'));
  assert.ok(markup.includes('<button type="submit" class="btn primary">Book</button>'));
  assert.ok(!markup.includes('class="error'));
});

test('FR-011 UI: renderBookForm shows a startTime field error', () => {
  const markup = renderBookForm({ itemId: 'item-1', errors: { startTime: 'startTime must be on a 15-minute boundary' } });

  assert.ok(markup.includes('<p class="error">startTime must be on a 15-minute boundary</p>'));
});

test('FR-011 UI: renderBookForm shows an endTime field error', () => {
  const markup = renderBookForm({ itemId: 'item-1', errors: { endTime: 'endTime must be after startTime' } });

  assert.ok(markup.includes('<p class="error">endTime must be after startTime</p>'));
});

test('FR-011 UI: renderBookForm shows a general error for unqualified messages', () => {
  const markup = renderBookForm({ itemId: 'item-1', errors: { general: 'Item is not available for booking.' } });

  assert.ok(markup.includes('<p class="error">Item is not available for booking.</p>'));
});

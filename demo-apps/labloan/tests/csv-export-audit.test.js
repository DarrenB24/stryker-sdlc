import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { updateBookingFlagsForItem } from '../routes/booking-flagging.js';

function getHeader(headers, name) {
  const key = Object.keys(headers || {}).find(
    (k) => k.toLowerCase() === name.toLowerCase()
  );
  return key ? headers[key] : undefined;
}

function toRequestCookie(setCookieValue) {
  return setCookieValue.split(';')[0];
}

function createUser(store, role, email) {
  return store.collection('users').insert({
    email,
    passwordHash: 'x',
    role,
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
}

function signInAs(store, user) {
  const { cookie } = startSession(store, user.id);
  return toRequestCookie(cookie);
}

async function setup(role) {
  const app = await createApp();
  const store = app.store;
  const user = createUser(store, role, `${role}@example.com`);
  const cookie = signInAs(store, user);
  return { app, store, user, headers: { cookie } };
}

function bodyText(res) {
  return typeof res.body === 'string' ? res.body : String(res.body);
}

// ---------- FR-022: exports ----------

test('FR-022: lab manager can export bookings CSV with header row and matching data, excluding out-of-range bookings', async () => {
  const { app, store, headers } = await setup('lab_manager');

  const item = store.collection('equipment').insert({ assetTag: 'EQ-1', name: 'Microscope' });
  const booker = store.collection('users').insert({
    email: 'booker@example.com',
    passwordHash: 'x',
    role: 'researcher',
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });

  store.collection('bookings').insert({
    itemId: item.id,
    userId: booker.id,
    startTime: '2026-01-10T10:00:00.000Z',
    endTime: '2026-01-10T11:00:00.000Z',
    status: 'confirmed',
  });
  store.collection('bookings').insert({
    itemId: item.id,
    userId: booker.id,
    startTime: '2026-02-05T10:00:00.000Z',
    endTime: '2026-02-05T11:00:00.000Z',
    status: 'confirmed',
  });

  const res = await app.inject(
    'GET',
    '/api/exports/bookings?startDate=2026-01-01&endDate=2026-01-31',
    undefined,
    headers
  );

  assert.equal(res.status, 200);
  const contentType = getHeader(res.headers, 'content-type');
  assert.ok(contentType && contentType.includes('text/csv'));
  const disposition = getHeader(res.headers, 'content-disposition');
  assert.ok(disposition && disposition.includes('bookings.csv'));

  const text = bodyText(res);
  const lines = text.split('\n');
  assert.equal(lines[0], 'itemAssetTag,itemName,bookerEmail,startTime,endTime,status');
  assert.ok(
    text.includes('EQ-1,Microscope,booker@example.com,2026-01-10T10:00:00.000Z,2026-01-10T11:00:00.000Z,confirmed')
  );
  assert.ok(!text.includes('2026-02-05T10:00:00.000Z'));
});

test('FR-022: auditor can export calibration history CSV with header row and matching data, excluding out-of-range calibrations', async () => {
  const { app, store, headers } = await setup('auditor');

  const item = store.collection('equipment').insert({ assetTag: 'EQ-2', name: 'Centrifuge' });
  const performer = store.collection('users').insert({
    email: 'tech@example.com',
    passwordHash: 'x',
    role: 'technician',
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });

  store.collection('calibrations').insert({
    itemId: item.id,
    date: '2026-01-15T00:00:00.000Z',
    result: 'pass',
    certificateReference: 'CERT-1',
    performedBy: performer.id,
  });
  store.collection('calibrations').insert({
    itemId: item.id,
    date: '2026-03-01T00:00:00.000Z',
    result: 'pass',
    certificateReference: 'CERT-2',
    performedBy: performer.id,
  });

  const res = await app.inject(
    'GET',
    '/api/exports/calibrations?startDate=2026-01-01&endDate=2026-01-31',
    undefined,
    headers
  );

  assert.equal(res.status, 200);
  const disposition = getHeader(res.headers, 'content-disposition');
  assert.ok(disposition && disposition.includes('calibrations.csv'));

  const text = bodyText(res);
  const lines = text.split('\n');
  assert.equal(
    lines[0],
    'itemAssetTag,itemName,date,result,certificateReference,performedByEmail'
  );
  assert.ok(
    text.includes('EQ-2,Centrifuge,2026-01-15T00:00:00.000Z,pass,CERT-1,tech@example.com')
  );
  assert.ok(!text.includes('CERT-2'));
});

test('FR-022: a user who is neither lab manager nor auditor is refused exporting bookings CSV', async () => {
  const { app, headers } = await setup('researcher');
  const res = await app.inject('GET', '/api/exports/bookings', undefined, headers);
  assert.equal(res.status, 403);
});

test('FR-022: a user who is neither lab manager nor auditor is refused exporting calibration history CSV', async () => {
  const { app, headers } = await setup('researcher');
  const res = await app.inject('GET', '/api/exports/calibrations', undefined, headers);
  assert.equal(res.status, 403);
});

test('FR-022: an unauthenticated request to export bookings is refused', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/exports/bookings', undefined, {});
  assert.equal(res.status, 401);
});

test('FR-022: a booking export row renders empty strings when the referenced item or user is missing', async () => {
  const { app, store, headers } = await setup('lab_manager');

  store.collection('bookings').insert({
    itemId: 'missing-item',
    userId: 'missing-user',
    startTime: '2026-01-10T10:00:00.000Z',
    endTime: '2026-01-10T11:00:00.000Z',
    status: 'confirmed',
  });

  const res = await app.inject(
    'GET',
    '/api/exports/bookings?startDate=2026-01-01&endDate=2026-01-31',
    undefined,
    headers
  );

  const text = bodyText(res);
  assert.ok(
    text.includes(',,,2026-01-10T10:00:00.000Z,2026-01-10T11:00:00.000Z,confirmed')
  );
});

test('FR-022: an exported CSV field containing a comma is quoted', async () => {
  const { app, store, headers } = await setup('lab_manager');

  const item = store.collection('equipment').insert({ assetTag: 'EQ-3', name: 'Scale, Deluxe' });
  const booker = store.collection('users').insert({
    email: 'b2@example.com',
    passwordHash: 'x',
    role: 'researcher',
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  store.collection('bookings').insert({
    itemId: item.id,
    userId: booker.id,
    startTime: '2026-01-12T10:00:00.000Z',
    endTime: '2026-01-12T11:00:00.000Z',
    status: 'confirmed',
  });

  const res = await app.inject(
    'GET',
    '/api/exports/bookings?startDate=2026-01-01&endDate=2026-01-31',
    undefined,
    headers
  );

  const text = bodyText(res);
  assert.ok(text.includes('"Scale, Deluxe"'));
});

test('FR-022: an invalid startDate on a booking export is refused with 400', async () => {
  const { app, headers } = await setup('lab_manager');
  const res = await app.inject(
    'GET',
    '/api/exports/bookings?startDate=not-a-date',
    undefined,
    headers
  );
  assert.equal(res.status, 400);
});

// ---------- FR-023: audit entries are immutable and flattened correctly ----------

test('FR-023: GET /api/audit flattens a raw record with multiple changed fields into one row per field', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-10T10:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-1',
    action: 'update',
    changes: {
      status: { from: 'available', to: 'retired' },
      name: { from: 'Old', to: 'New' },
    },
  });

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.status, 200);

  const statusRow = res.body.find((r) => r.field === 'status');
  const nameRow = res.body.find((r) => r.field === 'name');

  assert.ok(statusRow);
  assert.equal(statusRow.timestamp, '2026-01-10T10:00:00.000Z');
  assert.equal(statusRow.userId, user.id);
  assert.equal(statusRow.entityType, 'equipment');
  assert.equal(statusRow.entityId, 'item-1');
  assert.equal(statusRow.oldValue, 'available');
  assert.equal(statusRow.newValue, 'retired');

  assert.ok(nameRow);
  assert.equal(nameRow.oldValue, 'Old');
  assert.equal(nameRow.newValue, 'New');
});

test('FR-023: GET /api/audit flattens a raw record using the field/oldValue/newValue shape into a single row', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-11T09:00:00.000Z',
    actorId: user.id,
    entityType: 'booking',
    entityId: 'booking-1',
    field: 'status',
    oldValue: 'active',
    newValue: 'cancelled',
  });

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  const rows = res.body.filter((r) => r.entityId === 'booking-1');
  assert.equal(rows.length, 1);
  assert.equal(rows[0].field, 'status');
  assert.equal(rows[0].oldValue, 'active');
  assert.equal(rows[0].newValue, 'cancelled');
});

test('FR-023: GET /api/audit flattens a raw record with no changes and no field into a single null-field row', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-12T09:00:00.000Z',
    actorId: user.id,
    entityType: 'user',
    entityId: user.id,
    action: 'access-denied',
  });

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  const row = res.body.find((r) => r.entityId === user.id && r.entityType === 'user');
  assert.ok(row);
  assert.equal(row.field, null);
  assert.equal(row.oldValue, null);
  assert.equal(row.newValue, null);
});

test('FR-023: no PATCH route exists for /api/audit', async () => {
  const { app, headers } = await setup('lab_manager');
  const res = await app.inject('PATCH', '/api/audit', {}, headers);
  assert.ok([404, 405].includes(res.status));
});

test('FR-023: no PUT route exists for /api/audit', async () => {
  const { app, headers } = await setup('lab_manager');
  const res = await app.inject('PUT', '/api/audit', {}, headers);
  assert.ok([404, 405].includes(res.status));
});

test('FR-023: no DELETE route exists for /api/audit', async () => {
  const { app, headers } = await setup('lab_manager');
  const res = await app.inject('DELETE', '/api/audit', undefined, headers);
  assert.ok([404, 405].includes(res.status));
});

test('FR-023: no PATCH, PUT or DELETE route exists for /api/audit/:id', async () => {
  const { app, store, user, headers } = await setup('lab_manager');
  const record = store.collection('audit').insert({
    at: '2026-01-13T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-2',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  const patchRes = await app.inject('PATCH', `/api/audit/${record.id}`, {}, headers);
  assert.ok([404, 405].includes(patchRes.status));
  const putRes = await app.inject('PUT', `/api/audit/${record.id}`, {}, headers);
  assert.ok([404, 405].includes(putRes.status));
  const deleteRes = await app.inject('DELETE', `/api/audit/${record.id}`, undefined, headers);
  assert.ok([404, 405].includes(deleteRes.status));
});

test('FR-023: an audit entry remains retrievable after other requests are made against the app', async () => {
  const { app, store, user, headers } = await setup('lab_manager');
  store.collection('audit').insert({
    at: '2026-01-14T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-3',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  await app.inject('PATCH', '/api/audit', {}, headers);
  await app.inject('DELETE', '/api/audit', undefined, headers);

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  const row = res.body.find((r) => r.entityId === 'item-3');
  assert.ok(row);
});

// ---------- FR-024: audit trail filtering and access control ----------

test('FR-024: GET /api/audit with no filters returns every flattened row', async () => {
  const { app, store, user, headers } = await setup('auditor');

  store.collection('audit').insert({
    at: '2026-01-15T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-a',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });
  store.collection('audit').insert({
    at: '2026-01-16T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-b',
    changes: {
      status: { from: 'x', to: 'y' },
      name: { from: 'p', to: 'q' },
    },
  });

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.length, 3);
});

test('FR-024: GET /api/audit filtered by itemId returns only matching rows', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-17T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'match-item',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });
  store.collection('audit').insert({
    at: '2026-01-17T10:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'other-item',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  const res = await app.inject('GET', '/api/audit?itemId=match-item', undefined, headers);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].entityId, 'match-item');
});

test('FR-024: GET /api/audit filtered by userId returns only matching rows', async () => {
  const { app, store, user, headers } = await setup('lab_manager');
  const otherUser = createUser(store, 'technician', 'other@example.com');

  store.collection('audit').insert({
    at: '2026-01-18T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'item-x',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });
  store.collection('audit').insert({
    at: '2026-01-18T10:00:00.000Z',
    actorId: otherUser.id,
    entityType: 'equipment',
    entityId: 'item-y',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  const res = await app.inject('GET', `/api/audit?userId=${otherUser.id}`, undefined, headers);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].userId, otherUser.id);
});

test('FR-024: GET /api/audit filtered by startDate and endDate returns only matching rows', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-10T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'in-range',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });
  store.collection('audit').insert({
    at: '2026-03-01T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'out-of-range',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  const res = await app.inject(
    'GET',
    '/api/audit?startDate=2026-01-01&endDate=2026-01-31',
    undefined,
    headers
  );
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].entityId, 'in-range');
});

test('FR-024: GET /api/audit results are sorted descending by timestamp', async () => {
  const { app, store, user, headers } = await setup('lab_manager');

  store.collection('audit').insert({
    at: '2026-01-05T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'earlier',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });
  store.collection('audit').insert({
    at: '2026-01-20T09:00:00.000Z',
    actorId: user.id,
    entityType: 'equipment',
    entityId: 'later',
    field: 'status',
    oldValue: 'a',
    newValue: 'b',
  });

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.body[0].entityId, 'later');
  assert.equal(res.body[1].entityId, 'earlier');
});

test('FR-024: GET /api/audit with an invalid date filter is refused with 400', async () => {
  const { app, headers } = await setup('lab_manager');
  const res = await app.inject('GET', '/api/audit?startDate=not-a-date', undefined, headers);
  assert.equal(res.status, 400);
});

test('FR-024: a user who is neither lab manager nor auditor is refused reading the audit trail', async () => {
  const { app, headers } = await setup('researcher');
  const res = await app.inject('GET', '/api/audit', undefined, headers);
  assert.equal(res.status, 403);
});

test('FR-024: an unauthenticated request to read the audit trail is refused', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/audit', undefined, {});
  assert.equal(res.status, 401);
});

// ---------- FR-023: booking flag changes are audited the same way as other changes ----------

test('FR-023: a booking flag change audited via updateBookingFlagsForItem records the acting user, the same way as other changes', async () => {
  const { store, user, app, headers } = await setup('lab_manager');

  const equipment = store.collection('equipment').insert({ assetTag: 'EQ-023A', name: 'Spectrometer' });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    userId: user.id,
    startTime: '2026-06-01T09:00:00.000Z',
    endTime: '2026-06-01T10:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2025-02-04T00:00:00.000Z', user.id);

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  const row = res.body.find((r) => r.entityType === 'Booking' && r.entityId === booking.id);
  assert.ok(row);
  assert.equal(row.userId, user.id);
});

test('FR-023: a booking flag change audited via updateBookingFlagsForItem with no actorId still records userId: null', async () => {
  const { store, user, app, headers } = await setup('lab_manager');

  const equipment = store.collection('equipment').insert({ assetTag: 'EQ-023B', name: 'Balance' });
  const booking = store.collection('bookings').insert({
    itemId: equipment.id,
    userId: user.id,
    startTime: '2026-06-01T09:00:00.000Z',
    endTime: '2026-06-01T10:00:00.000Z',
    status: 'active',
    flagged: false,
    flagReason: '',
  });

  updateBookingFlagsForItem(store, equipment.id, '2025-02-04T00:00:00.000Z');

  const res = await app.inject('GET', '/api/audit', undefined, headers);
  const row = res.body.find((r) => r.entityType === 'Booking' && r.entityId === booking.id);
  assert.ok(row);
  assert.equal(row.userId, null);
});

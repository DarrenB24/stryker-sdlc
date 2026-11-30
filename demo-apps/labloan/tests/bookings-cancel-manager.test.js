import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { renderCancelForm, isReasonBlank } from '../public/features/bookings-cancel-manager.js';

async function signedInHeaders(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: hashPassword('x'),
    role,
  });
  const { cookie } = startSession(app.store, user.id);
  const cookieHeader = cookie.split(';')[0];
  return { headers: { cookie: cookieHeader }, user };
}

test('FR-013: lab_manager cancelling a booking (already started) sets status, cancelledBy, cancelReason and returns 200', async () => {
  const app = await createApp();
  const { headers, user } = await signedInHeaders(app, 'lab_manager');
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date(Date.now() - 3600000).toISOString(),
    endTime: new Date(Date.now() + 3600000).toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: 'Equipment recalled' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'cancelled');
  assert.equal(res.body.cancelledBy, user.id);
  assert.equal(res.body.cancelReason, 'Equipment recalled');
  assert.equal(res.body.id, booking.id);
});

test('FR-013: missing reason returns 400 Missing required field: reason', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'lab_manager');
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date().toISOString(),
    endTime: new Date().toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, {}, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: reason');
});

test('FR-013: blank reason returns 400 Missing required field: reason', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'lab_manager');
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date().toISOString(),
    endTime: new Date().toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: '   ' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: reason');
});

test('FR-013: unknown booking id returns 404', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'lab_manager');

  const res = await app.inject('POST', '/api/bookings/does-not-exist/manager-cancel', { reason: 'test' }, headers);

  assert.equal(res.status, 404);
});

test('FR-013: cancelling a booking whose item is In use leaves the equipment record completely unchanged', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'lab_manager');
  const equipment = app.store.collection('equipment').insert({
    name: 'Oscilloscope',
    status: 'In use',
  });
  const booking = app.store.collection('bookings').insert({
    itemId: equipment.id,
    userId: 'other-user',
    startTime: new Date(Date.now() - 3600000).toISOString(),
    endTime: new Date(Date.now() + 3600000).toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: 'Needs repair' }, headers);

  assert.equal(res.status, 200);
  const refetched = app.store.collection('equipment').get(equipment.id);
  assert.deepEqual(refetched, equipment);
});

test('FR-013: a non-lab_manager caller is refused', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'researcher');
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date().toISOString(),
    endTime: new Date().toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: 'test' }, headers);

  assert.ok(res.status === 403 || res.status === 401);
  if (res.status === 403) {
    assert.equal(res.body.error, 'Not allowed for your role');
  }
});

test('FR-013: an unauthenticated caller is refused with 401', async () => {
  const app = await createApp();
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date().toISOString(),
    endTime: new Date().toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: 'test' }, {});

  assert.equal(res.status, 401);
});

test('FR-013: a cancelled booking is retained and remains retrievable rather than deleted', async () => {
  const app = await createApp();
  const { headers } = await signedInHeaders(app, 'lab_manager');
  const booking = app.store.collection('bookings').insert({
    itemId: 'item-1',
    userId: 'other-user',
    startTime: new Date().toISOString(),
    endTime: new Date().toISOString(),
    status: 'active',
    flagged: false,
  });

  const res = await app.inject('POST', `/api/bookings/${booking.id}/manager-cancel`, { reason: 'test reason' }, headers);
  assert.equal(res.status, 200);

  const stillThere = app.store.collection('bookings').get(booking.id);
  assert.ok(stillThere);
  assert.equal(stillThere.status, 'cancelled');
  assert.equal(stillThere.cancelReason, 'test reason');
});

test('FR-015 (UI, pure): renderCancelForm contains the card, textarea, bookingId input and confirm button', () => {
  const out = renderCancelForm();
  assert.match(out, /class="card"/);
  assert.match(out, /<textarea[^>]*name="reason"/);
  assert.match(out, /<input[^>]*name="bookingId"/);
  assert.match(out, /<button[^>]*type="submit"[^>]*>/);
  assert.match(out, /Confirm cancel/);
  assert.doesNotMatch(out, /class="error/);
});

test('FR-015 (UI, pure): renderCancelForm({ error }) contains class="error" and the escaped error text', () => {
  const out = renderCancelForm({ error: 'Enter a reason to cancel this booking.' });
  assert.match(out, /class="error/);
  assert.ok(out.includes('Enter a reason to cancel this booking.'));
});

test('FR-015 (UI, pure): isReasonBlank returns true for undefined, null, empty and whitespace-only reasons', () => {
  assert.equal(isReasonBlank(undefined), true);
  assert.equal(isReasonBlank(null), true);
  assert.equal(isReasonBlank(''), true);
  assert.equal(isReasonBlank('   '), true);
});

test('FR-015 (UI, pure): isReasonBlank returns false for a non-blank reason', () => {
  assert.equal(isReasonBlank('broken'), false);
});

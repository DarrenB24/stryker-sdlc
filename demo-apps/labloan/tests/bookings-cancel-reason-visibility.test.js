import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

test('FR-013: the manager-given cancellation reason is visible to the booker via GET /api/bookings/mine', async () => {
  const app = await createApp();

  const passwordHash = await hashPassword('x');
  const booker = await app.store.collection('users').insert({
    email: 'booker-fr013@example.com',
    passwordHash,
    role: 'member',
  });
  const manager = await app.store.collection('users').insert({
    email: 'manager-fr013@example.com',
    passwordHash,
    role: 'lab_manager',
  });
  const item = await app.store.collection('items').insert({
    name: 'Oscilloscope',
    assetTag: 'AT-FR013',
    status: 'available',
  });
  const booking = await app.store.collection('bookings').insert({
    userId: booker.id,
    itemId: item.id,
    startTime: new Date(Date.now() - 3600_000).toISOString(),
    endTime: new Date(Date.now() + 3600_000).toISOString(),
    status: 'active',
  });

  const managerSession = await startSession(app.store, manager.id);
  const managerCookie = `sid=${managerSession.token}`;

  const reason = 'Equipment recalled for emergency maintenance';
  const cancelRes = await app.inject(
    'POST',
    `/api/bookings/${booking.id}/manager-cancel`,
    { reason },
    { cookie: managerCookie }
  );
  assert.equal(cancelRes.status, 200);
  assert.equal(cancelRes.body.status, 'cancelled');
  assert.equal(cancelRes.body.cancelledBy, manager.id);
  assert.equal(cancelRes.body.cancelReason, reason);

  const bookerSession = await startSession(app.store, booker.id);
  const bookerCookie = `sid=${bookerSession.token}`;

  const mineRes = await app.inject('GET', '/api/bookings/mine', undefined, { cookie: bookerCookie });
  assert.equal(mineRes.status, 200);

  const past = mineRes.body.past || [];
  const upcoming = mineRes.body.upcoming || [];
  const found = [...upcoming, ...past].find((b) => b.id === booking.id);

  assert.ok(found, 'cancelled booking should appear in GET /api/bookings/mine response');
  assert.equal(found.status, 'cancelled');
  assert.equal(found.cancelledBy, manager.id);
  assert.equal(found.cancelReason, reason);
  assert.ok(
    past.some((b) => b.id === booking.id),
    'cancelled booking should appear in the past array'
  );
});

test('FR-013: cancelReason is undefined for bookings that were never manager-cancelled', async () => {
  const app = await createApp();

  const passwordHash = await hashPassword('x');
  const booker = await app.store.collection('users').insert({
    email: 'booker-fr013b@example.com',
    passwordHash,
    role: 'member',
  });
  const item = await app.store.collection('items').insert({
    name: 'Multimeter',
    assetTag: 'AT-FR013B',
    status: 'available',
  });
  const booking = await app.store.collection('bookings').insert({
    userId: booker.id,
    itemId: item.id,
    startTime: new Date(Date.now() + 3600_000).toISOString(),
    endTime: new Date(Date.now() + 7200_000).toISOString(),
    status: 'active',
  });

  const bookerSession = await startSession(app.store, booker.id);
  const bookerCookie = `sid=${bookerSession.token}`;

  const mineRes = await app.inject('GET', '/api/bookings/mine', undefined, { cookie: bookerCookie });
  assert.equal(mineRes.status, 200);

  const past = mineRes.body.past || [];
  const upcoming = mineRes.body.upcoming || [];
  const found = [...upcoming, ...past].find((b) => b.id === booking.id);

  assert.ok(found, 'booking should appear in GET /api/bookings/mine response');
  assert.equal(found.cancelReason, undefined);
});

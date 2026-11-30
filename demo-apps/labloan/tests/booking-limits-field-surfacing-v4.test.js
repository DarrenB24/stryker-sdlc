import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

function isoAt(daysFromNow, hour, minute) {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + daysFromNow);
  d.setUTCHours(hour, minute, 0, 0);
  return d.toISOString();
}

async function makeResearcher(app, email) {
  const user = app.store.collection('users').insert({
    email,
    role: 'researcher',
    passwordHash: 'not-used-in-this-test',
  });
  const { token } = await startSession(app.store, user.id);
  return { user, cookie: `sid=${token}` };
}

function makeEquipment(app, name) {
  return app.store.collection('equipment').insert({
    name,
    status: 'available',
    calibrationDueDate: isoAt(730, 0, 0),
  });
}

test('FR-011: refuses a researcher booking over 8 hours naming field endTime and the 8-hour rule', async () => {
  const app = await createApp();
  const { cookie } = await makeResearcher(app, 'over-eight-hours@test.com');
  const equipment = makeEquipment(app, 'Spectrometer');

  const startTime = isoAt(1, 9, 0);
  const endTime = isoAt(1, 17, 15); // 8h15m span

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: equipment.id, startTime, endTime },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot exceed 8 hours.');
  assert.equal(res.body.field, 'endTime');
});

test('FR-011: refuses a researcher booking starting more than 30 days out naming field startTime and the 30-day rule', async () => {
  const app = await createApp();
  const { cookie } = await makeResearcher(app, 'past-thirty-days@test.com');
  const equipment = makeEquipment(app, 'Centrifuge');

  const startTime = isoAt(31, 10, 0);
  const endTime = isoAt(31, 11, 0); // 1 hour span, well under the 8-hour limit

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: equipment.id, startTime, endTime },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(
    res.body.error,
    'Researcher bookings cannot start more than 30 days from now.'
  );
  assert.equal(res.body.field, 'startTime');
});

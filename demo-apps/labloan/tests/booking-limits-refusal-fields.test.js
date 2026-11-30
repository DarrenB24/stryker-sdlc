import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

function next15(date) {
  const ms = 15 * 60 * 1000;
  return new Date(Math.ceil(date.getTime() / ms) * ms);
}

async function makeResearcher(app) {
  const user = app.store.collection('users').insert({
    email: 'researcher-field-test@example.com',
    name: 'Field Test Researcher',
    role: 'researcher',
  });
  const { token } = await startSession(app.store, user.id);
  return { user, cookie: `sid=${token}` };
}

function makeEquipment(app) {
  const farFuture = new Date(Date.now() + 1000 * 60 * 60 * 24 * 365).toISOString();
  return app.store.collection('equipment').insert({
    name: 'Field Test Equipment',
    status: 'available',
    calibrationDueDate: farFuture,
  });
}

test('FR-011: refuses a booking over 8 hours, naming field endTime and the 8-hour rule', async () => {
  const app = await createApp();
  const { cookie } = await makeResearcher(app);
  const equipment = makeEquipment(app);

  const start = next15(new Date(Date.now() + 1000 * 60 * 60 * 2));
  const end = new Date(start.getTime() + (8 * 60 + 15) * 60 * 1000);

  const res = await app.inject(
    'POST',
    '/api/bookings',
    {
      itemId: equipment.id,
      startTime: start.toISOString(),
      endTime: end.toISOString(),
    },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot exceed 8 hours.');
  assert.equal(res.body.field, 'endTime');
});

test('FR-011: refuses a booking starting more than 30 days out, naming field startTime and the 30-day rule', async () => {
  const app = await createApp();
  const { cookie } = await makeResearcher(app);
  const equipment = makeEquipment(app);

  const start = next15(new Date(Date.now() + 1000 * 60 * 60 * 24 * 31));
  const end = new Date(start.getTime() + 60 * 60 * 1000);

  const res = await app.inject(
    'POST',
    '/api/bookings',
    {
      itemId: equipment.id,
      startTime: start.toISOString(),
      endTime: end.toISOString(),
    },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot start more than 30 days from now.');
  assert.equal(res.body.field, 'startTime');
});

test('FR-011: the existing >=3 unended-bookings refusal still carries no field property', async () => {
  const app = await createApp();
  const { cookie } = await makeResearcher(app);

  const bookings = [];
  for (let i = 0; i < 3; i++) {
    const equipment = makeEquipment(app);
    const start = next15(new Date(Date.now() + 1000 * 60 * 60 * (3 + i * 24)));
    const end = new Date(start.getTime() + 60 * 60 * 1000);
    bookings.push({ equipment, start, end });
  }

  for (const { equipment, start, end } of bookings) {
    const res = await app.inject(
      'POST',
      '/api/bookings',
      {
        itemId: equipment.id,
        startTime: start.toISOString(),
        endTime: end.toISOString(),
      },
      { cookie }
    );
    assert.equal(res.status, 200);
  }

  const extraEquipment = makeEquipment(app);
  const extraStart = next15(new Date(Date.now() + 1000 * 60 * 60 * 200));
  const extraEnd = new Date(extraStart.getTime() + 60 * 60 * 1000);

  const res = await app.inject(
    'POST',
    '/api/bookings',
    {
      itemId: extraEquipment.id,
      startTime: extraStart.toISOString(),
      endTime: extraEnd.toISOString(),
    },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(
    res.body.error,
    'Researchers may not hold more than 3 bookings that have not yet ended.'
  );
  assert.equal(res.body.field, undefined);
});

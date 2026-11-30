import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import {
  cycleLabel,
  statusBadgeClass,
  renderTable,
  renderDetail,
} from '../public/features/load-create.js';

async function makeActor(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: 'x',
  });
  const { token } = await startSession(app.store, user.id);
  return { user, headers: { cookie: 'sid=' + token } };
}

test('FR-015 creates a load as technician with status open and defaults', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'technician');

  const res = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0042', sterilizerId: 'STER-1', cycleType: 'steam' },
    headers
  );

  assert.equal(res.status, 201);
  assert.ok(res.body.load);
  assert.equal(res.body.load.number, 'ST-0042');
  assert.equal(res.body.load.sterilizerId, 'STER-1');
  assert.equal(res.body.load.cycleType, 'steam');
  assert.equal(res.body.load.status, 'open');
  assert.equal(res.body.load.biRequired, false);
  assert.equal(res.body.load.biResult, null);
});

test('FR-015 rejects a duplicate load number with 400', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'technician');

  const first = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0100', sterilizerId: 'STER-1', cycleType: 'steam' },
    headers
  );
  assert.equal(first.status, 201);

  const second = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0100', sterilizerId: 'STER-2', cycleType: 'steam' },
    headers
  );
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'load number already in use');
});

test('FR-015 rejects a non-technician signed-in user with 403', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'nurse');

  const res = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0200', sterilizerId: 'STER-1', cycleType: 'steam' },
    headers
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-015 rejects creating a load with no session as 403 Forbidden', async () => {
  const app = await createApp();

  const res = await app.inject('POST', '/api/loads', {
    number: 'ST-0201',
    sterilizerId: 'STER-1',
    cycleType: 'steam',
  });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-015 rejects a load missing sterilizerId with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'technician');

  const res = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0300', cycleType: 'steam' },
    headers
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: sterilizerId');
});

test('FR-015 rejects an invalid cycle type with 400', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'technician');

  const res = await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0400', sterilizerId: 'STER-1', cycleType: 'gas' },
    headers
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'cycle type must be steam or low_temperature');
});

test('FR-015 rejects GET /api/loads without a session with 401', async () => {
  const app = await createApp();

  const res = await app.inject('GET', '/api/loads');
  assert.equal(res.status, 401);
});

test('FR-015 GET /api/loads returns created loads newest-first with exact fields', async () => {
  const app = await createApp();
  const { headers } = await makeActor(app, 'technician');

  await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0500', sterilizerId: 'STER-1', cycleType: 'steam' },
    headers
  );
  await app.inject(
    'POST',
    '/api/loads',
    { number: 'ST-0501', sterilizerId: 'STER-2', cycleType: 'low_temperature' },
    headers
  );

  const res = await app.inject('GET', '/api/loads', undefined, headers);
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.loads));
  assert.equal(res.body.loads.length, 2);

  assert.equal(res.body.loads[0].number, 'ST-0501');
  assert.equal(res.body.loads[1].number, 'ST-0500');

  const entry = res.body.loads[0];
  const expectedKeys = [
    'id',
    'number',
    'sterilizerId',
    'cycleType',
    'status',
    'createdBy',
    'biRequired',
    'biResult',
    'physicalResult',
    'chemicalResult',
  ].sort();
  assert.deepEqual(Object.keys(entry).sort(), expectedKeys);
});

test('FR-015 cycleLabel maps steam and low_temperature, passes through unknown values', () => {
  assert.equal(cycleLabel('steam'), 'Steam');
  assert.equal(cycleLabel('low_temperature'), 'Low temperature');
  assert.equal(cycleLabel('weird'), 'weird');
});

test('FR-015 statusBadgeClass maps open/released/failed, otherwise empty string', () => {
  assert.equal(statusBadgeClass('open'), 'accent');
  assert.equal(statusBadgeClass('released'), 'green');
  assert.equal(statusBadgeClass('failed'), 'red');
  assert.equal(statusBadgeClass('other'), '');
});

test('FR-015 renderTable shows empty state when there are no loads', () => {
  const out = renderTable([]);
  assert.ok(out.includes('No open loads yet — create one above from Assembled trays.'));
});

test('FR-015 renderTable includes each load\'s fields and a data-id attribute', () => {
  const loads = [
    {
      id: 'load-1',
      number: 'ST-0042',
      sterilizerId: 'STER-9',
      cycleType: 'steam',
      status: 'open',
      createdBy: 'user-1',
      biRequired: false,
      biResult: null,
      physicalResult: null,
      chemicalResult: null,
    },
  ];
  const out = renderTable(loads);
  assert.ok(out.includes('ST-0042'));
  assert.ok(out.includes('STER-9'));
  assert.ok(out.includes(cycleLabel('steam')));
  assert.ok(out.includes('class="badge'));
  assert.ok(out.includes(statusBadgeClass('open')));
  assert.ok(out.includes('open'));
  assert.ok(out.includes('user-1'));
  assert.ok(out.includes('data-id="load-1"'));
});

test('FR-015 renderDetail returns empty string for null or undefined', () => {
  assert.equal(renderDetail(null), '');
  assert.equal(renderDetail(undefined), '');
});

test('FR-015 renderDetail includes the load\'s number, sterilizerId, cycle label, status badge and createdBy', () => {
  const load = {
    id: 'load-2',
    number: 'ST-0043',
    sterilizerId: 'STER-5',
    cycleType: 'low_temperature',
    status: 'released',
    createdBy: 'user-2',
  };
  const out = renderDetail(load);
  assert.ok(out.includes('ST-0043'));
  assert.ok(out.includes('STER-5'));
  assert.ok(out.includes(cycleLabel('low_temperature')));
  assert.ok(out.includes('badge'));
  assert.ok(out.includes('released'));
  assert.ok(out.includes('user-2'));
});

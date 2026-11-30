import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { validateInstrumentCount } from '../public/features/tray-create.js';

let counter = 0;
async function createSignedInUser(app, role) {
  counter += 1;
  const user = app.store.collection('users').insert({
    email: `user${counter}@example.com`,
    role,
    passwordHash: hashPassword('x'),
  });
  const session = await startSession(app.store, user.id);
  return { user, cookie: session.cookie };
}

function validTrayBody(overrides = {}) {
  return {
    code: 'TR-00001',
    name: 'Basic Pack',
    serviceLine: 'Ortho',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    instruments: [{ name: 'Scissors', expectedCount: 2 }],
    ...overrides,
  };
}

test('FR-008 creates a tray with status decontamination for a signed-in supervisor', async () => {
  const app = await createApp();
  const { user, cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject('POST', '/api/trays', validTrayBody(), { cookie });

  assert.equal(res.status, 201);
  assert.equal(res.body.tray.code, 'TR-00001');
  assert.equal(res.body.tray.status, 'decontamination');
  assert.equal(res.body.tray.hasImplants, false);
  assert.ok(res.body.tray.id);
  assert.equal(res.body.instruments.length, 1);
  assert.equal(res.body.instruments[0].name, 'Scissors');
  assert.equal(res.body.instruments[0].expectedCount, 2);
  assert.equal(res.body.instruments[0].trayId, res.body.tray.id);

  const storedTrays = app.store.collection('trays').all({ code: 'TR-00001' });
  assert.equal(storedTrays.length, 1);
  const storedInstruments = app.store.collection('trayInstruments').all({ trayId: res.body.tray.id });
  assert.equal(storedInstruments.length, 1);

  const auditEntries = app.store.collection('audit').all({ entityId: res.body.tray.id });
  assert.ok(auditEntries.some((entry) => entry.action === 'create' && entry.entityType === 'tray' && entry.actorId === user.id));
});

test('FR-008 refuses a tray ID that does not match the TR- plus 5-digit pattern', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject('POST', '/api/trays', validTrayBody({ code: 'BAD-CODE' }), { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray id must be "TR-" followed by 5 digits');
});

test('FR-008 refuses a tray ID already used by another tray', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const first = await app.inject('POST', '/api/trays', validTrayBody(), { cookie });
  assert.equal(first.status, 201);

  const dup = await app.inject('POST', '/api/trays', validTrayBody(), { cookie });

  assert.equal(dup.status, 400);
  assert.equal(dup.body.error, 'tray id already in use');
});

test('FR-008 refuses a negative instrument expected count', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject(
    'POST',
    '/api/trays',
    validTrayBody({ instruments: [{ name: 'Clamp', expectedCount: -1 }] }),
    { cookie },
  );

  assert.equal(res.status, 400);
  assert.match(res.body.error, /expected count/);
});

test('FR-008 refuses a non-whole-number instrument expected count', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject(
    'POST',
    '/api/trays',
    validTrayBody({ instruments: [{ name: 'Clamp', expectedCount: 1.5 }] }),
    { cookie },
  );

  assert.equal(res.status, 400);
  assert.match(res.body.error, /expected count/);
});

test('FR-008 refuses a method value other than steam or low_temperature', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject('POST', '/api/trays', validTrayBody({ method: 'dry_heat' }), { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'method must be steam or low_temperature');
});

test('FR-008 refuses a wrapping value other than wrap or rigid_container', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject('POST', '/api/trays', validTrayBody({ wrapping: 'foil' }), { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'wrapping must be wrap or rigid_container');
});

test('FR-008 refuses a non-supervisor signed-in user with 403', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'technician');

  const res = await app.inject('POST', '/api/trays', validTrayBody(), { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-008 refuses an unauthenticated request with 403', async () => {
  const app = await createApp();

  const res = await app.inject('POST', '/api/trays', validTrayBody(), {});

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-008 refuses a tray submitted without a name', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const body = validTrayBody();
  delete body.name;

  const res = await app.inject('POST', '/api/trays', body, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: name');
});

test('FR-008 refuses a tray submitted without a service line', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const body = validTrayBody();
  delete body.serviceLine;

  const res = await app.inject('POST', '/api/trays', body, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: serviceLine');
});

test('FR-008 refuses a tray submitted with an empty instrument list', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const res = await app.inject('POST', '/api/trays', validTrayBody({ instruments: [] }), { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'instrument list is required');
});

test('FR-008 refuses a tray submitted with instruments missing entirely', async () => {
  const app = await createApp();
  const { cookie } = await createSignedInUser(app, 'supervisor');

  const body = validTrayBody();
  delete body.instruments;

  const res = await app.inject('POST', '/api/trays', body, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'instrument list is required');
});

test('FR-008 validateInstrumentCount accepts whole numbers of 0 or more', () => {
  assert.equal(validateInstrumentCount(0), true);
  assert.equal(validateInstrumentCount(5), true);
});

test('FR-008 validateInstrumentCount rejects negative numbers', () => {
  assert.equal(validateInstrumentCount(-1), false);
});

test('FR-008 validateInstrumentCount rejects non-whole numbers', () => {
  assert.equal(validateInstrumentCount(1.5), false);
});

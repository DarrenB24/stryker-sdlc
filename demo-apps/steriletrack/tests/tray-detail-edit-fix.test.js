import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function makeSupervisorCookie(app) {
  const passwordHash = await hashPassword('Sup3rvisor!');
  const user = app.store.collection('users').insert({
    email: `supervisor-${Date.now()}-${Math.random()}@example.com`,
    passwordHash,
    role: 'supervisor',
  });
  const { cookie } = await startSession(app.store, user.id);
  return cookie;
}

function makeTray(app, overrides = {}) {
  return app.store.collection('trays').insert({
    code: 'TR-00001',
    name: 'General Surgery Tray',
    serviceLine: 'General Surgery',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status: 'open',
    ...overrides,
  });
}

test('FR-009: accepts editing method to low_temperature on a tray already using that value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { method: 'low_temperature' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { method: 'low_temperature' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.method, 'low_temperature');
  assert.equal(res.body.tray.status, 'open');
});

test('FR-009: accepts editing wrapping to rigid_container on a tray already using that value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { wrapping: 'rigid_container' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { wrapping: 'rigid_container' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.wrapping, 'rigid_container');
  assert.equal(res.body.tray.status, 'open');
});

test('FR-009: accepts editing name, serviceLine, method, wrapping and hasImplants together without changing status', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, {
    name: 'Old Name',
    serviceLine: 'Orthopedics',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    status: 'open',
  });

  const res = await app.inject(
    'PUT',
    `/api/trays/${tray.id}`,
    {
      name: 'New Name',
      serviceLine: 'Cardiology',
      method: 'low_temperature',
      wrapping: 'rigid_container',
      hasImplants: true,
    },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.name, 'New Name');
  assert.equal(res.body.tray.serviceLine, 'Cardiology');
  assert.equal(res.body.tray.method, 'low_temperature');
  assert.equal(res.body.tray.wrapping, 'rigid_container');
  assert.equal(res.body.tray.hasImplants, true);
  assert.equal(res.body.tray.status, 'open');
});

test('FR-009: editing a tray leaves a non-open status unchanged', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { status: 'released' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { name: 'Updated Name' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.name, 'Updated Name');
  assert.equal(res.body.tray.status, 'released');
});

test('FR-009: accepts editing code to a new valid, unique value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { code: 'TR-00001' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: 'TR-00099' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.code, 'TR-00099');
  assert.equal(res.body.tray.status, 'open');
});

test('FR-009: accepts editing a tray code to its own current value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { code: 'TR-00001' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: 'TR-00001' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.code, 'TR-00001');
});

test('FR-009: refuses editing method to an invalid value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { method: 'autoclave' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'method must be one of: steam, low_temperature');
});

test('FR-009: refuses editing wrapping to an invalid value', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app);

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { wrapping: 'plastic_bag' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'wrapping must be one of: wrap, rigid_container');
});

test('FR-009: refuses editing code to a value that does not match the TR-##### pattern', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const tray = makeTray(app, { code: 'TR-00001' });

  const res = await app.inject('PUT', `/api/trays/${tray.id}`, { code: 'NOT-A-VALID-ID' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray id must be "TR-" followed by 5 digits');

  const after = await app.inject('GET', `/api/trays/${tray.id}`, undefined, { cookie });
  assert.equal(after.body.tray.code, 'TR-00001');
});

test('FR-009: refuses editing code to one already used by another tray', async () => {
  const app = await createApp();
  const cookie = await makeSupervisorCookie(app);
  const trayA = makeTray(app, { code: 'TR-00001' });
  const trayB = makeTray(app, { code: 'TR-00002' });

  const res = await app.inject('PUT', `/api/trays/${trayB.id}`, { code: 'TR-00001' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray id already in use');

  const after = await app.inject('GET', `/api/trays/${trayB.id}`, undefined, { cookie });
  assert.equal(after.body.tray.code, 'TR-00002');
  assert.ok(trayA.id !== trayB.id);
});

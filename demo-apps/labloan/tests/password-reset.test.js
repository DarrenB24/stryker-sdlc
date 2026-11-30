import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function seedUser(app, overrides = {}) {
  const user = app.store.collection('users').insert({
    email: overrides.email ?? `user-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: hashPassword('whatever-12chars'),
    role: overrides.role ?? 'researcher',
    active: true,
    failedSignInCount: 0,
    ...overrides,
  });
  return user;
}

async function signInAs(app, user) {
  const { cookie } = startSession(app.store, user.id);
  return { cookie };
}

test('FR-004 lab_manager resets a user password (>=12 chars) returns 200 {} and updates passwordHash and failedSignInCount', async () => {
  const app = await createApp();
  const manager = await seedUser(app, { role: 'lab_manager' });
  const target = await seedUser(app, { role: 'researcher', failedSignInCount: 3 });
  const { cookie } = await signInAs(app, manager);
  const originalHash = target.passwordHash;

  const res = await app.inject('POST', `/api/users/${target.id}/reset-password`, { newPassword: 'brand-new-password-123' }, { cookie });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  const updated = app.store.collection('users').get(target.id);
  assert.notEqual(updated.passwordHash, originalHash);
  assert.equal(updated.failedSignInCount, 0);
});

test('FR-004 reset with newPassword under 12 chars returns 400 naming field newPassword', async () => {
  const app = await createApp();
  const manager = await seedUser(app, { role: 'lab_manager' });
  const target = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, manager);

  const res = await app.inject('POST', `/api/users/${target.id}/reset-password`, { newPassword: 'short1234' }, { cookie });

  assert.equal(res.status, 400);
  assert.deepEqual(res.body, { error: 'newPassword must be at least 12 characters' });
});

test('FR-004 reset on a non-existent user id returns 404', async () => {
  const app = await createApp();
  const manager = await seedUser(app, { role: 'lab_manager' });
  const { cookie } = await signInAs(app, manager);

  const res = await app.inject('POST', '/api/users/does-not-exist/reset-password', { newPassword: 'brand-new-password-123' }, { cookie });

  assert.equal(res.status, 404);
  assert.deepEqual(res.body, { error: 'User not found' });
});

test('FR-004 FR-005 a non-lab_manager calling reset-password on another user gets 403 and an audit record of the attempt', async () => {
  const app = await createApp();
  const researcher = await seedUser(app, { role: 'researcher' });
  const target = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, researcher);

  const res = await app.inject('POST', `/api/users/${target.id}/reset-password`, { newPassword: 'brand-new-password-123' }, { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Not allowed for your role' });

  const records = app.store.collection('audit').all({
    entityType: 'user',
    action: 'access-denied',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) =>
      r.changes &&
      r.changes.path &&
      r.changes.path.to === `/api/users/${target.id}/reset-password` &&
      r.changes.method &&
      r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an audit record with changes.path.to and changes.method.to matching the refused request');
});

test('FR-005 a non-lab_manager calling POST /api/users receives 403 with an audit record of the attempt', async () => {
  const app = await createApp();
  const researcher = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, researcher);

  const res = await app.inject('POST', '/api/users', { email: 'new@example.com', password: 'brand-new-password-123', role: 'technician' }, { cookie });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Not allowed for your role' });

  const records = app.store.collection('audit').all({
    entityType: 'user',
    action: 'access-denied',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) =>
      r.changes &&
      r.changes.path &&
      r.changes.path.to === '/api/users' &&
      r.changes.method &&
      r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an audit record with changes.path.to and changes.method.to matching the refused request');
});

test('FR-005 a non-lab_manager calling POST /api/equipment gets 403 and an audit record of the attempt', async () => {
  const app = await createApp();
  const researcher = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, researcher);

  const res = await app.inject('POST', '/api/equipment', {
    assetTag: 'EQ-200',
    name: 'Centrifuge',
    category: 'lab',
    location: 'Room 1',
    calibrationIntervalDays: 30,
    lastCalibrationDate: '2026-01-01',
  }, { cookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const records = app.store.collection('audit').all({
    action: 'access-denied',
    entityType: 'user',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) =>
      r.changes &&
      r.changes.path &&
      r.changes.path.to === '/api/equipment' &&
      r.changes.method &&
      r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an audit record with changes.path.to and changes.method.to matching the refused request');
});

test('FR-005 a non-lab_manager calling POST /api/equipment/:id/retire gets 403 and an audit record of the attempt', async () => {
  const app = await createApp();
  const researcher = await seedUser(app, { role: 'researcher' });
  const item = app.store.collection('equipment').insert({ assetTag: 'EQ-100', status: 'available' });
  const { cookie } = await signInAs(app, researcher);

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 403);

  const records = app.store.collection('audit').all({
    action: 'access-denied',
    entityType: 'user',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) =>
      r.changes &&
      r.changes.path &&
      r.changes.path.to === `/api/equipment/${item.id}/retire` &&
      r.changes.method &&
      r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an audit record with changes.path.to and changes.method.to matching the refused request');
});

test('FR-005 a lab_manager calling both POST /api/users and POST /api/users/:id/reset-password succeeds', async () => {
  const app = await createApp();
  const manager = await seedUser(app, { role: 'lab_manager' });
  const target = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, manager);

  const createRes = await app.inject('POST', '/api/users', { email: 'created-by-manager@example.com', password: 'brand-new-password-123', role: 'technician' }, { cookie });
  assert.ok(createRes.status >= 200 && createRes.status < 300, `expected 2xx, got ${createRes.status}`);

  const resetRes = await app.inject('POST', `/api/users/${target.id}/reset-password`, { newPassword: 'brand-new-password-123' }, { cookie });
  assert.ok(resetRes.status >= 200 && resetRes.status < 300, `expected 2xx, got ${resetRes.status}`);
});

test('FR-004 audit entry for the password change never contains the plaintext password or its hash', async () => {
  const app = await createApp();
  const manager = await seedUser(app, { role: 'lab_manager' });
  const target = await seedUser(app, { role: 'researcher' });
  const { cookie } = await signInAs(app, manager);

  const plaintext = 'super-secret-plain-password';
  const res = await app.inject('POST', `/api/users/${target.id}/reset-password`, { newPassword: plaintext }, { cookie });
  assert.equal(res.status, 200);

  const records = app.store.collection('audit').all({
    entityType: 'user',
    entityId: target.id,
    action: 'update',
  });
  assert.ok(records.length >= 1);

  const serialized = JSON.stringify(app.store.snapshot().audit);
  assert.ok(!serialized.includes(plaintext));
  assert.ok(!serialized.includes('scrypt:'));
});

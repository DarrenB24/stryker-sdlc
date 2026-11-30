import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword } from '../lib/accounts.js';

test('FR-004: sign-in revokes isStaff in the response when the account is no longer on the allowlist', async () => {
  const app = await createApp();
  const passwordHash = hashPassword('password123');
  const user = app.store.collection('users').insert({
    email: 'demoted@example.com',
    passwordHash,
    isStaff: true,
  });

  const res = await app.inject('POST', '/api/sessions', {
    email: 'demoted@example.com',
    password: 'password123',
  });

  assert.equal(res.status, 200);
  assert.equal(res.body.email, 'demoted@example.com');
  assert.equal(res.body.accountId, user.id);
  assert.equal(res.body.isStaff, false);
});

test('FR-004: sign-in persists the revoked isStaff status on the account record', async () => {
  const app = await createApp();
  const passwordHash = hashPassword('password123');
  const user = app.store.collection('users').insert({
    email: 'demoted2@example.com',
    passwordHash,
    isStaff: true,
  });

  await app.inject('POST', '/api/sessions', {
    email: 'demoted2@example.com',
    password: 'password123',
  });

  const stored = app.store.collection('users').get(user.id);
  assert.equal(stored.isStaff, false);
});

test('FR-004: sign-in does not fall back to a previously stored true isStaff value for an email absent from the allowlist', async () => {
  const app = await createApp();
  const passwordHash = hashPassword('password123');
  app.store.collection('users').insert({
    email: 'wasstaffonce@example.com',
    passwordHash,
    isStaff: true,
  });

  const res = await app.inject('POST', '/api/sessions', {
    email: 'wasstaffonce@example.com',
    password: 'password123',
  });

  assert.notEqual(res.body.isStaff, true);
  assert.equal(res.body.isStaff, false);
});

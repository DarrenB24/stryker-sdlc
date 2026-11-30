import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function makeUser(app, { email, role, active = true }) {
  const passwordHash = await hashPassword('Password123!');
  return app.store.collection('users').insert({ email, passwordHash, role, active });
}

test('FR-005: deactivating removes every session row for the target user immediately', async () => {
  const app = await createApp();
  const target = await makeUser(app, { email: 'target5@example.com', role: 'technician' });
  const supervisor = await makeUser(app, { email: 'supervisor5@example.com', role: 'supervisor' });

  const { cookie } = await startSession(app.store, target.id);
  const sessionsBefore = app.store.collection('sessions').all({ userId: target.id });
  assert.equal(sessionsBefore.length, 1);
  const session = sessionsBefore[0];

  const before = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.equal(before.status, 200);

  const { cookie: supervisorCookie } = await startSession(app.store, supervisor.id);
  const res = await app.inject('POST', `/api/users/${target.id}/deactivate`, {}, { cookie: supervisorCookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.user.active, false);

  assert.equal(app.store.collection('sessions').get(session.id), undefined);
});

test("FR-005: a deactivated user's next request with their existing session cookie is refused with 401 immediately", async () => {
  const app = await createApp();
  const target = await makeUser(app, { email: 'target5b@example.com', role: 'technician' });
  const supervisor = await makeUser(app, { email: 'supervisor5b@example.com', role: 'supervisor' });

  const { cookie } = await startSession(app.store, target.id);

  const before = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.equal(before.status, 200);

  const { cookie: supervisorCookie } = await startSession(app.store, supervisor.id);
  const deactivateRes = await app.inject('POST', `/api/users/${target.id}/deactivate`, {}, { cookie: supervisorCookie });
  assert.equal(deactivateRes.status, 200);

  const after = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.equal(after.status, 401);
  assert.equal(after.body.error, 'Not signed in');
});

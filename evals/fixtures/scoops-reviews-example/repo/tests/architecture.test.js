// Architecture requirements: single-process server, store-backed persistence, session auth,
// staff role resolution, and the consistent {error:{code,message,fields?}} schema (DEC-006).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.js';
import { createStore } from '../lib/store.js';
import { createRouter, dispatch, HttpError, requireFields } from '../lib/router.js';

// TR-036: best-effort persistence initialization.
test('store persists data across restarts when a backing file exists', () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-store-'));
  const file = join(dir, 'db.json');
  try {
    const first = createStore({ file });
    const inserted = first.collection('flavors').insert({ name: 'Vanilla' });

    const restarted = createStore({ file });
    const found = restarted.collection('flavors').get(inserted.id);
    assert.ok(found);
    assert.equal(found.name, 'Vanilla');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('store starts with empty collections and no errors when no persistence file exists', () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-store-'));
  const file = join(dir, 'missing', 'db.json');
  try {
    assert.equal(existsSync(file), false);
    const store = createStore({ file });
    assert.deepEqual(store.collection('flavors').all(), []);
    assert.deepEqual(store.collection('sessions').all(), []);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

// TR-037, TR-038: session-based authentication and staff role resolution.
test('login with an allowlisted email creates a staff session that can access staff endpoints', async () => {
  const app = await createApp();
  const login = await app.inject('POST', '/api/auth/login', { email: 'admin@example.com' });
  assert.equal(login.status, 200);
  assert.equal(login.body.role, 'staff');
  assert.ok(login.body.sessionId);
  assert.match(login.headers['Set-Cookie'], /sessionId=/);

  const staffCheck = await app.inject('GET', '/api/staff/test', {}, login.body.sessionId);
  assert.equal(staffCheck.status, 200);
  assert.deepEqual(staffCheck.body, { ok: true });
});

test('login with a non-allowlisted email creates a member session refused for staff endpoints', async () => {
  const app = await createApp();
  const login = await app.inject('POST', '/api/auth/login', { email: 'member@example.com' });
  assert.equal(login.status, 200);
  assert.equal(login.body.role, 'member');

  const staffCheck = await app.inject('GET', '/api/staff/test', {}, login.body.sessionId);
  assert.equal(staffCheck.status, 403);
  assert.equal(staffCheck.body.error.code, 'FORBIDDEN');
});

test('protected endpoints reject requests without a valid session cookie', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/me');
  assert.equal(res.status, 401);
  assert.equal(res.body.error.code, 'UNAUTHORIZED');
});

test('protected endpoints accept requests with a valid session cookie', async () => {
  const app = await createApp();
  const login = await app.inject('POST', '/api/auth/login', { email: 'member@example.com' });
  const me = await app.inject('GET', '/api/me', {}, login.body.sessionId);
  assert.equal(me.status, 200);
  assert.deepEqual(me.body, { email: 'member@example.com', role: 'member' });
});

test('logout invalidates the session so it can no longer be used', async () => {
  const app = await createApp();
  const login = await app.inject('POST', '/api/auth/login', { email: 'member@example.com' });
  const logout = await app.inject('POST', '/api/auth/logout', {}, login.body.sessionId);
  assert.equal(logout.status, 204);

  const me = await app.inject('GET', '/api/me', {}, login.body.sessionId);
  assert.equal(me.status, 401);
});

// TR-039: staff-only operations live under /api/staff.
test('staff endpoints are namespaced under /api/staff', async () => {
  const app = await createApp();
  const staffRoutes = app.router.routes.filter(route => route.pattern.startsWith('/api/staff'));
  assert.ok(staffRoutes.length > 0);
});

// TR-041: consistent {error:{code,message,fields?}} schema across 400/401/403/404/409.
test('400 validation error uses the standard error schema', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/login', {});
  assert.equal(res.status, 400);
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.body.error.code, 'MISSING_EMAIL');
  assert.equal(typeof res.body.error.message, 'string');
});

test('401 authentication error uses the standard error schema', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/me');
  assert.equal(res.status, 401);
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.body.error.code, 'UNAUTHORIZED');
  assert.equal(typeof res.body.error.message, 'string');
});

test('403 authorization error uses the standard error schema', async () => {
  const app = await createApp();
  const login = await app.inject('POST', '/api/auth/login', { email: 'member@example.com' });
  const res = await app.inject('GET', '/api/staff/test', {}, login.body.sessionId);
  assert.equal(res.status, 403);
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.body.error.code, 'FORBIDDEN');
  assert.equal(typeof res.body.error.message, 'string');
});

test('404 not-found error uses the standard error schema', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/does-not-exist');
  assert.equal(res.status, 404);
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.body.error.code, 'NOT_FOUND');
  assert.equal(typeof res.body.error.message, 'string');
});

test('409 conflict error uses the standard error schema', async () => {
  const router = createRouter();
  router.post('/api/test/conflict', () => {
    throw new HttpError(409, 'CONFLICT', 'A matching record already exists');
  });
  const res = await dispatch(router, { method: 'POST', path: '/api/test/conflict', body: {} });
  assert.equal(res.status, 409);
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.body.error.code, 'CONFLICT');
  assert.equal(typeof res.body.error.message, 'string');
});

test('invalid email format is rejected with INVALID_EMAIL', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/login', { email: 'not-an-email' });
  assert.equal(res.status, 400);
  assert.equal(res.body.error.code, 'INVALID_EMAIL');
});

test('requireFields throws MISSING_FIELDS with the missing field names in error.fields', () => {
  assert.throws(
    () => requireFields({ name: 'Vanilla' }, ['name', 'price']),
    err => {
      assert.ok(err instanceof HttpError);
      assert.equal(err.status, 400);
      assert.equal(err.code, 'MISSING_FIELDS');
      assert.deepEqual(err.fields, ['price']);
      return true;
    },
  );
});

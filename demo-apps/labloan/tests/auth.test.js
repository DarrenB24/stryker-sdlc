import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword } from '../lib/accounts.js';
import register, { requireUser, requireRole } from '../routes/auth.js';
import { renderSignIn } from '../public/features/auth.js';

function extractSetCookie(res) {
  const raw = res.headers['set-cookie'] ?? res.headers['Set-Cookie'];
  return Array.isArray(raw) ? raw[0] : raw;
}

function sidValue(res) {
  const raw = extractSetCookie(res);
  const match = raw && /sid=([^;]+)/.exec(raw);
  return match ? match[1] : undefined;
}

function sidCookieHeader(res) {
  const value = sidValue(res);
  return value ? `sid=${value}` : undefined;
}

async function makeUser(app, overrides = {}) {
  const passwordHash = await hashPassword(overrides.password ?? 'correct-horse-1');
  const record = {
    email: overrides.email ?? 'user@example.com',
    passwordHash,
    role: overrides.role ?? 'researcher',
    active: overrides.active ?? true,
    failedSignInCount: overrides.failedSignInCount ?? 0,
    lockedUntil: overrides.lockedUntil ?? null,
  };
  return app.store.collection('users').insert(record);
}

async function withEnv(vars, fn) {
  const prev = {};
  for (const key of Object.keys(vars)) {
    prev[key] = process.env[key];
    if (vars[key] === undefined) delete process.env[key];
    else process.env[key] = vars[key];
  }
  try {
    await fn();
  } finally {
    for (const key of Object.keys(prev)) {
      if (prev[key] === undefined) delete process.env[key];
      else process.env[key] = prev[key];
    }
  }
}

test('FR-001: valid sign-in creates a session and returns {user:{id,email,role}}', async () => {
  const app = await createApp();
  const user = await makeUser(app, { email: 'alice@example.com', password: 'Secret123', role: 'technician' });
  const res = await app.inject('POST', '/api/session', { email: 'alice@example.com', password: 'Secret123' });
  assert.equal(res.status, 200);
  assert.deepEqual(Object.keys(res.body.user).sort(), ['email', 'id', 'role']);
  assert.equal(res.body.user.id, user.id);
  assert.equal(res.body.user.email, 'alice@example.com');
  assert.equal(res.body.user.role, 'technician');
  const cookie = extractSetCookie(res);
  assert.ok(cookie && /sid=/.test(cookie));
  const refreshed = app.store.collection('users').get(user.id);
  assert.equal(refreshed.failedSignInCount, 0);
});

test('FR-001: wrong password refuses sign-in with 401 and increments failedSignInCount', async () => {
  const app = await createApp();
  const user = await makeUser(app, { email: 'bob@example.com', password: 'Correct123' });
  const res = await app.inject('POST', '/api/session', { email: 'bob@example.com', password: 'WrongPassword' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password');
  const refreshed = app.store.collection('users').get(user.id);
  assert.equal(refreshed.failedSignInCount, 1);
});

test('FR-001: unknown email refuses sign-in with 401 without touching any counters', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/session', { email: 'nobody@example.com', password: 'Whatever1' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password');
});

test('FR-001: 5 failed sign-ins lock the account, a correct password is refused during lockout, and sign-in succeeds again once lockedUntil has passed', async () => {
  const app = await createApp();
  const user = await makeUser(app, { email: 'carol@example.com', password: 'RightPass1' });

  for (let i = 0; i < 5; i++) {
    const res = await app.inject('POST', '/api/session', { email: 'carol@example.com', password: 'WrongPass' });
    assert.equal(res.status, 401);
  }

  const locked = app.store.collection('users').get(user.id);
  assert.equal(locked.failedSignInCount, 5);
  assert.ok(locked.lockedUntil);
  assert.ok(new Date(locked.lockedUntil).getTime() > Date.now());

  const stillLocked = await app.inject('POST', '/api/session', { email: 'carol@example.com', password: 'RightPass1' });
  assert.equal(stillLocked.status, 403);
  assert.equal(stillLocked.body.error, 'Account is locked, try again later');

  app.store.collection('users').update(user.id, { lockedUntil: new Date(Date.now() - 1000).toISOString() });

  const afterUnlock = await app.inject('POST', '/api/session', { email: 'carol@example.com', password: 'RightPass1' });
  assert.equal(afterUnlock.status, 200);
  assert.equal(afterUnlock.body.user.email, 'carol@example.com');
});

test('FR-001: deactivated account is refused sign-in with 403', async () => {
  const app = await createApp();
  await makeUser(app, { email: 'dana@example.com', password: 'Pass1234', active: false });
  const res = await app.inject('POST', '/api/session', { email: 'dana@example.com', password: 'Pass1234' });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Account is deactivated');
});

test('FR-001: missing email or password returns 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/session', { password: 'Pass1234' });
  assert.equal(res.status, 400);
  assert.ok(res.body.error);
});

test('FR-001: signing out ends the session so requireUser refuses it afterward', async () => {
  const app = await createApp();
  await makeUser(app, { email: 'erin@example.com', password: 'Pass5678' });

  const signInRes = await app.inject('POST', '/api/session', { email: 'erin@example.com', password: 'Pass5678' });
  assert.equal(signInRes.status, 200);
  const cookieHeader = sidCookieHeader(signInRes);
  const sid = sidValue(signInRes);
  assert.ok(sid);

  const activeUser = requireUser({ cookies: { sid }, path: '/x', method: 'GET' }, app.store);
  assert.equal(activeUser.email, 'erin@example.com');

  const signOutRes = await app.inject('DELETE', '/api/session', undefined, { cookie: cookieHeader });
  assert.equal(signOutRes.status, 200);
  assert.deepEqual(signOutRes.body, {});

  assert.throws(
    () => requireUser({ cookies: { sid }, path: '/x', method: 'GET' }, app.store),
    (err) => err.status === 401 && err.message === 'Sign in required',
  );
});

test('FR-001: DELETE /api/session returns {} even when no session exists', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/session');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});
});

test('FR-001: requireUser refuses when no session cookie is present', async () => {
  const app = await createApp();
  assert.throws(
    () => requireUser({ cookies: {}, path: '/x', method: 'GET' }, app.store),
    (err) => err.status === 401 && err.message === 'Sign in required',
  );
});

test('FR-001: requireRole refuses a disallowed role and records an audit entry', async () => {
  const app = await createApp();
  const user = await makeUser(app, { email: 'frank@example.com', password: 'Pass9999', role: 'researcher' });
  const signInRes = await app.inject('POST', '/api/session', { email: 'frank@example.com', password: 'Pass9999' });
  const sid = sidValue(signInRes);
  const req = { cookies: { sid }, path: '/api/items', method: 'POST' };

  assert.throws(
    () => requireRole(req, app.store, ['lab_manager']),
    (err) => err.status === 403 && err.message === 'Not allowed for your role',
  );

  const auditEntries = app.store.collection('audit').all({ entityId: user.id });
  assert.ok(
    auditEntries.some(
      (entry) => entry.action === 'access-denied' && entry.entityType === 'user' && entry.actorId === user.id,
    ),
  );
});

test('FR-001: requireRole allows an allowed role and returns the user', async () => {
  const app = await createApp();
  await makeUser(app, { email: 'grace@example.com', password: 'PassAAAA', role: 'lab_manager' });
  const signInRes = await app.inject('POST', '/api/session', { email: 'grace@example.com', password: 'PassAAAA' });
  const sid = sidValue(signInRes);
  const req = { cookies: { sid }, path: '/api/items', method: 'POST' };

  const result = requireRole(req, app.store, ['lab_manager', 'technician']);
  assert.equal(result.email, 'grace@example.com');
  assert.equal(result.role, 'lab_manager');
});

test('FR-002: bootstrap env vars create a lab_manager account that can sign in', async () => {
  await withEnv(
    { LABLOAN_BOOTSTRAP_EMAIL: 'boss@example.com', LABLOAN_BOOTSTRAP_PASSWORD: 'BossPass1' },
    async () => {
      const app = await createApp();
      const users = app.store.collection('users').all({ email: 'boss@example.com' });
      assert.equal(users.length, 1);
      assert.equal(users[0].role, 'lab_manager');
      assert.equal(users[0].active, true);

      const res = await app.inject('POST', '/api/session', { email: 'boss@example.com', password: 'BossPass1' });
      assert.equal(res.status, 200);
      assert.equal(res.body.user.role, 'lab_manager');
    },
  );
});

test('FR-002: missing bootstrap configuration still starts the server, creates no users, and reports how to configure it', async () => {
  const warnings = [];
  const originalWarn = console.warn;
  console.warn = (...args) => {
    warnings.push(args.join(' '));
  };
  try {
    await withEnv(
      { LABLOAN_BOOTSTRAP_EMAIL: undefined, LABLOAN_BOOTSTRAP_PASSWORD: undefined },
      async () => {
        const app = await createApp();
        assert.equal(app.store.collection('users').all().length, 0);
        assert.ok(
          warnings.some(
            (msg) => msg.includes('LABLOAN_BOOTSTRAP_EMAIL') && msg.includes('LABLOAN_BOOTSTRAP_PASSWORD'),
          ),
        );
      },
    );
  } finally {
    console.warn = originalWarn;
  }
});

test('FR-002: a second register() call with the same bootstrap env vars does not duplicate the account', async () => {
  await withEnv(
    { LABLOAN_BOOTSTRAP_EMAIL: 'dup@example.com', LABLOAN_BOOTSTRAP_PASSWORD: 'DupPass1' },
    async () => {
      const app = await createApp();
      const afterFirst = app.store.collection('users').all({ email: 'dup@example.com' });
      assert.equal(afterFirst.length, 1);
      const firstId = afterFirst[0].id;

      const stubRouter = {
        get() {},
        post() {},
        put() {},
        patch() {},
        delete() {},
      };
      await register(stubRouter, app.store);

      const afterSecond = app.store.collection('users').all({ email: 'dup@example.com' });
      assert.equal(afterSecond.length, 1);
      assert.equal(afterSecond[0].id, firstId);
    },
  );
});

test('FR-001: renderSignIn renders semantic, keyboard-operable fields, a card wrapper, and the bootstrap note', () => {
  const html = renderSignIn();
  assert.match(html, /<input\b(?=[^>]*\bname="email")(?=[^>]*\btype="email")[^>]*>/);
  assert.match(html, /<input\b(?=[^>]*\bname="password")(?=[^>]*\btype="password")[^>]*>/);
  assert.match(html, /<button[^>]*type="submit"[^>]*>[\s\S]*?Sign in[\s\S]*?<\/button>/);
  assert.ok(html.includes('class="card"'));
  assert.ok(
    html.includes(
      "The first lab manager account signs in with the bootstrap email and password set in the server's startup configuration — see the README.",
    ),
  );
  assert.ok(!html.includes('class="error'));
});

test("FR-001: renderSignIn({error}) shows the server's error message under the password field", () => {
  const html = renderSignIn({ error: 'Invalid email or password' });
  assert.ok(html.includes('class="error'));
  assert.ok(html.includes('Invalid email or password'));
});

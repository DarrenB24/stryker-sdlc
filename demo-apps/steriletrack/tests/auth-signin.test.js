import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword } from '../lib/accounts.js';
import { validate, mapSignInError } from '../public/features/auth-signin.js';

function getSetCookieRaw(res) {
  const headers = res.headers || {};
  const key = Object.keys(headers).find((k) => k.toLowerCase() === 'set-cookie');
  if (!key) return undefined;
  const value = headers[key];
  return Array.isArray(value) ? value[0] : value;
}

function getCookiePair(res) {
  const raw = getSetCookieRaw(res);
  return raw ? raw.split(';')[0] : undefined;
}

function insertUser(app, overrides = {}) {
  const password = overrides.password || 'correct-password-123';
  const user = app.store.collection('users').insert({
    email: overrides.email || 'user@example.com',
    passwordHash: hashPassword(password),
    role: overrides.role || 'technician',
    active: overrides.active !== undefined ? overrides.active : true,
    failedSignInCount: overrides.failedSignInCount !== undefined ? overrides.failedSignInCount : 0,
    lockedUntil: overrides.lockedUntil !== undefined ? overrides.lockedUntil : null,
  });
  return { user, password };
}

function withEnv(vars, fn) {
  const saved = {};
  for (const key of Object.keys(vars)) {
    saved[key] = process.env[key];
    if (vars[key] === undefined) delete process.env[key];
    else process.env[key] = vars[key];
  }
  return Promise.resolve()
    .then(fn)
    .finally(() => {
      for (const key of Object.keys(saved)) {
        if (saved[key] === undefined) delete process.env[key];
        else process.env[key] = saved[key];
      }
    });
}

// ---- Sign-in: validation ----

test('FR-002 sign-in rejects a request missing email with 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/sign-in', { password: 'whatever12345' });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: email');
});

test('FR-002 sign-in rejects a request missing password with 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/sign-in', { email: 'a@example.com' });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: password');
});

// ---- Sign-in: success ----

test('FR-002 creates a server-side session and sets an HttpOnly cookie on successful sign-in', async () => {
  const app = await createApp();
  const { user, password } = insertUser(app, { email: 'ok@example.com', role: 'technician' });

  const res = await app.inject('POST', '/api/auth/sign-in', { email: 'ok@example.com', password });

  assert.equal(res.status, 200);
  assert.equal(res.body.user.id, user.id);
  assert.equal(res.body.user.email, 'ok@example.com');
  assert.equal(res.body.user.role, 'technician');

  const rawCookie = getSetCookieRaw(res);
  assert.ok(rawCookie, 'expected a Set-Cookie header on successful sign-in');
  assert.match(rawCookie, /httponly/i);
});

test('FR-002 a successful sign-in resets the consecutive-failure count to 0', async () => {
  const app = await createApp();
  const { password } = insertUser(app, {
    email: 'resets@example.com',
    failedSignInCount: 3,
    lockedUntil: null,
  });

  const signIn = await app.inject('POST', '/api/auth/sign-in', { email: 'resets@example.com', password });
  assert.equal(signIn.status, 200);

  const record = app.store.collection('users').all({ email: 'resets@example.com' })[0];
  assert.equal(record.failedSignInCount, 0);
  assert.equal(record.lockedUntil, null);
});

// ---- Sign-in: unknown / wrong password ----

test('FR-002 sign-in refuses an unknown email with 401', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/sign-in', {
    email: 'nobody@example.com',
    password: 'whatever12345',
  });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Incorrect email or password');
});

test('FR-002 a wrong password is refused and increments the failure count', async () => {
  const app = await createApp();
  const { user } = insertUser(app, { email: 'wrongpw@example.com' });

  const res = await app.inject('POST', '/api/auth/sign-in', {
    email: 'wrongpw@example.com',
    password: 'totally-wrong-pass',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Incorrect email or password');

  const record = app.store.collection('users').get(user.id);
  assert.equal(record.failedSignInCount, 1);
});

// ---- Sign-in: deactivated account ----

test('FR-002 a deactivated account is refused even with correct credentials', async () => {
  const app = await createApp();
  const { user, password } = insertUser(app, {
    email: 'deactivated@example.com',
    active: false,
    failedSignInCount: 0,
  });

  const res = await app.inject('POST', '/api/auth/sign-in', { email: 'deactivated@example.com', password });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Account is deactivated');

  const record = app.store.collection('users').get(user.id);
  assert.equal(record.failedSignInCount, 0);
  assert.equal(record.lockedUntil, null);
});

// ---- Sign-in: lockout after 5 failures ----

test('FR-002 locks the account after 5 consecutive failed attempts and refuses a 6th attempt even with the correct password', async () => {
  const app = await createApp();
  const { user, password } = insertUser(app, { email: 'lockme@example.com' });

  for (let i = 0; i < 5; i++) {
    const res = await app.inject('POST', '/api/auth/sign-in', {
      email: 'lockme@example.com',
      password: 'wrong-password-attempt',
    });
    assert.equal(res.status, 401);
  }

  const afterFive = app.store.collection('users').get(user.id);
  assert.equal(afterFive.failedSignInCount, 5);
  assert.ok(afterFive.lockedUntil);
  assert.ok(new Date(afterFive.lockedUntil) > new Date());

  const sixth = await app.inject('POST', '/api/auth/sign-in', { email: 'lockme@example.com', password });
  assert.equal(sixth.status, 423);
  assert.equal(sixth.body.error, 'Account locked, try again in 15 minutes');
});

test('FR-002 refuses sign-in while locked even before 5 attempts were reached by this request chain (lockedUntil in the future)', async () => {
  const app = await createApp();
  const future = new Date(Date.now() + 10 * 60000).toISOString();
  const { password } = insertUser(app, {
    email: 'alreadylocked@example.com',
    failedSignInCount: 5,
    lockedUntil: future,
  });

  const res = await app.inject('POST', '/api/auth/sign-in', { email: 'alreadylocked@example.com', password });
  assert.equal(res.status, 423);
  assert.equal(res.body.error, 'Account locked, try again in 15 minutes');
});

test('FR-002 once the lock period has passed, the next attempt is evaluated normally on its credentials (success)', async () => {
  const app = await createApp();
  const past = new Date(Date.now() - 1000).toISOString();
  const { user, password } = insertUser(app, {
    email: 'unlocked@example.com',
    failedSignInCount: 5,
    lockedUntil: past,
  });

  const res = await app.inject('POST', '/api/auth/sign-in', { email: 'unlocked@example.com', password });

  assert.equal(res.status, 200);
  assert.equal(res.body.user.id, user.id);
});

test('FR-002 once the lock period has passed, a wrong password is evaluated normally (401, not locked)', async () => {
  const app = await createApp();
  const past = new Date(Date.now() - 1000).toISOString();
  insertUser(app, {
    email: 'unlocked-wrong@example.com',
    failedSignInCount: 5,
    lockedUntil: past,
  });

  const res = await app.inject('POST', '/api/auth/sign-in', {
    email: 'unlocked-wrong@example.com',
    password: 'still-wrong-password',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Incorrect email or password');
});

// ---- Sign-out ----

test('FR-002 sign-out requires an active session', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/sign-out', {});
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Not signed in');
});

test('FR-002 signing out invalidates the session immediately so further requests with that cookie are refused', async () => {
  const app = await createApp();
  const { password } = insertUser(app, { email: 'signout@example.com' });

  const signIn = await app.inject('POST', '/api/auth/sign-in', { email: 'signout@example.com', password });
  const cookie = getCookiePair(signIn);
  assert.ok(cookie);

  const signOut = await app.inject('POST', '/api/auth/sign-out', {}, { cookie });
  assert.equal(signOut.status, 200);
  assert.deepEqual(signOut.body, {});

  const again = await app.inject('POST', '/api/auth/sign-out', {}, { cookie });
  assert.equal(again.status, 401);
  assert.equal(again.body.error, 'Not signed in');
});

// ---- Bootstrap supervisor account ----

test('FR-001 bootstraps a supervisor account from environment config that can then sign in', async () => {
  await withEnv(
    {
      BOOTSTRAP_SUPERVISOR_EMAIL: 'boss@example.com',
      BOOTSTRAP_SUPERVISOR_PASSWORD: 'supervisor-pass-123',
    },
    async () => {
      const app = await createApp();
      const res = await app.inject('POST', '/api/auth/sign-in', {
        email: 'boss@example.com',
        password: 'supervisor-pass-123',
      });
      assert.equal(res.status, 200);
      assert.equal(res.body.user.email, 'boss@example.com');
      assert.equal(res.body.user.role, 'supervisor');
    }
  );
});

test('FR-001 creates nothing and does not throw when bootstrap env vars are missing', async () => {
  await withEnv(
    {
      BOOTSTRAP_SUPERVISOR_EMAIL: undefined,
      BOOTSTRAP_SUPERVISOR_PASSWORD: undefined,
    },
    async () => {
      const app = await createApp();
      const res = await app.inject('POST', '/api/auth/sign-in', {
        email: 'nobody-bootstrapped@example.com',
        password: 'whatever-password-12',
      });
      assert.equal(res.status, 401);
    }
  );
});

test('FR-001 creates nothing when the bootstrap password is under 12 characters', async () => {
  await withEnv(
    {
      BOOTSTRAP_SUPERVISOR_EMAIL: 'shortpass@example.com',
      BOOTSTRAP_SUPERVISOR_PASSWORD: 'short1',
    },
    async () => {
      const app = await createApp();
      const res = await app.inject('POST', '/api/auth/sign-in', {
        email: 'shortpass@example.com',
        password: 'short1',
      });
      assert.equal(res.status, 401);
    }
  );
});

// ---- UI pure helpers ----

test('UI validate flags a missing email and an invalid email format', () => {
  const missing = validate({ email: '', password: 'something' });
  assert.ok(missing.email);
  assert.ok(!('password' in missing));

  const badFormat = validate({ email: 'not-an-email', password: 'something' });
  assert.ok(badFormat.email);

  const valid = validate({ email: 'a@b.co', password: 'something' });
  assert.ok(!('email' in valid));
  assert.ok(!('password' in valid));
});

test('UI validate flags a missing password', () => {
  const errors = validate({ email: 'a@b.co', password: '' });
  assert.ok(errors.password);
  assert.ok(!('email' in errors));
});

test('UI mapSignInError maps an incorrect-password error to the password field', () => {
  const result = mapSignInError('Incorrect email or password');
  assert.equal(result.field, 'password');
  assert.equal(result.text, 'Incorrect email or password');
});

test('UI mapSignInError maps a deactivated-account error to the form', () => {
  const result = mapSignInError('Account is deactivated');
  assert.equal(result.field, 'form');
  assert.match(result.text, /deactivated/i);
});

test('UI mapSignInError maps a locked-account error to the form', () => {
  const result = mapSignInError('Account locked, try again in 15 minutes');
  assert.equal(result.field, 'form');
  assert.match(result.text, /locked/i);
  assert.match(result.text, /15 minutes/i);
});

test('UI mapSignInError passes through unrecognized messages as a form-level error', () => {
  const result = mapSignInError('Some unexpected server message');
  assert.equal(result.field, 'form');
  assert.equal(result.text, 'Some unexpected server message');
});

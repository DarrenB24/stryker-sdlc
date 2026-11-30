import { test } from 'node:test';
import assert from 'node:assert/strict';
import { writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.js';
import { hashPassword } from '../lib/accounts.js';
import { renderSignIn, renderSummary } from '../public/features/sessions.js';

function extractSidToken(setCookieHeader) {
  const match = /sid=([^;]*)/.exec(setCookieHeader || '');
  return match ? match[1] : '';
}

async function createUser(app, email, password, isStaff = false) {
  return app.store.collection('users').insert({
    email,
    passwordHash: hashPassword(password),
    isStaff,
  });
}

test('FR-002: correct credentials create a session, set an HttpOnly cookie, and expire ~24h after creation', async () => {
  const app = await createApp();
  await createUser(app, 'alice@example.com', 'password123', false);

  const res = await app.inject('POST', '/api/sessions', {
    email: 'alice@example.com',
    password: 'password123',
  });

  assert.equal(res.status, 200);
  assert.equal(res.body.email, 'alice@example.com');
  assert.equal(res.body.isStaff, false);
  assert.ok(res.body.accountId);

  const setCookie = res.headers['set-cookie'];
  assert.ok(setCookie, 'expected a set-cookie header');
  const cookieStr = Array.isArray(setCookie) ? setCookie.join(';') : setCookie;
  assert.match(cookieStr, /^sid=/);
  assert.match(cookieStr.toLowerCase(), /httponly/);

  const sessions = app.store.collection('sessions').all();
  assert.equal(sessions.length, 1);
  const session = sessions[0];
  const diffMs = new Date(session.expiresAt).getTime() - new Date(session.createdAt).getTime();
  const twentyFourHoursMs = 24 * 60 * 60 * 1000;
  assert.ok(
    Math.abs(diffMs - twentyFourHoursMs) < 60 * 1000,
    `expected expiresAt - createdAt to be ~24h, got ${diffMs}ms`
  );
});

test('FR-002: unknown email returns 401 with a generic error message', async () => {
  const app = await createApp();

  const res = await app.inject('POST', '/api/sessions', {
    email: 'nobody@example.com',
    password: 'whatever123',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Incorrect email or password');
});

test('FR-002: wrong password on a known email returns 401 with the identical generic error message', async () => {
  const app = await createApp();
  await createUser(app, 'bob@example.com', 'correctpassword', false);

  const res = await app.inject('POST', '/api/sessions', {
    email: 'bob@example.com',
    password: 'wrongpassword',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Incorrect email or password');
});

test('FR-003: signing out invalidates the session and clears the cookie', async () => {
  const app = await createApp();
  await createUser(app, 'carol@example.com', 'password123', false);

  const signInRes = await app.inject('POST', '/api/sessions', {
    email: 'carol@example.com',
    password: 'password123',
  });
  assert.equal(signInRes.status, 200);
  const token = extractSidToken(
    Array.isArray(signInRes.headers['set-cookie'])
      ? signInRes.headers['set-cookie'][0]
      : signInRes.headers['set-cookie']
  );
  assert.ok(token);

  const signOutRes = await app.inject('DELETE', '/api/sessions', undefined, {
    cookie: 'sid=' + token,
  });
  assert.equal(signOutRes.status, 200);
  assert.deepEqual(signOutRes.body, {});
  const clearedCookie = Array.isArray(signOutRes.headers['set-cookie'])
    ? signOutRes.headers['set-cookie'].join(';')
    : signOutRes.headers['set-cookie'];
  assert.ok(clearedCookie, 'expected a set-cookie header clearing the cookie');
  assert.match(clearedCookie, /sid=;/);
  assert.match(clearedCookie, /Max-Age=0/);
});

test('FR-003: a subsequent request using the signed-out session cookie is treated as not signed in', async () => {
  const app = await createApp();
  await createUser(app, 'dave@example.com', 'password123', false);

  const signInRes = await app.inject('POST', '/api/sessions', {
    email: 'dave@example.com',
    password: 'password123',
  });
  const token = extractSidToken(
    Array.isArray(signInRes.headers['set-cookie'])
      ? signInRes.headers['set-cookie'][0]
      : signInRes.headers['set-cookie']
  );

  await app.inject('DELETE', '/api/sessions', undefined, { cookie: 'sid=' + token });

  const staleRes = await app.inject('GET', '/api/sessions/current', undefined, {
    cookie: 'sid=' + token,
  });
  assert.equal(staleRes.status, 200);
  assert.deepEqual(staleRes.body, { signedIn: false, email: null, isStaff: false });
});

test('GET /api/sessions/current returns signedIn:true with email and isStaff while signed in', async () => {
  // FR-004: isStaff is re-evaluated against the allowlist at sign-in, so erin's email must be
  // on the allowlist in effect for this createApp() for the stored isStaff:true to be confirmed.
  const originalEnv = process.env.STAFF_ALLOWLIST_FILE;
  const dir = mkdtempSync(join(tmpdir(), 'staff-allowlist-'));
  const allowlistPath = join(dir, 'staff-allowlist.txt');

  try {
    writeFileSync(allowlistPath, 'erin@example.com\n');
    process.env.STAFF_ALLOWLIST_FILE = allowlistPath;

    const app = await createApp();
    await createUser(app, 'erin@example.com', 'password123', true);

    const signInRes = await app.inject('POST', '/api/sessions', {
      email: 'erin@example.com',
      password: 'password123',
    });
    const token = extractSidToken(
      Array.isArray(signInRes.headers['set-cookie'])
        ? signInRes.headers['set-cookie'][0]
        : signInRes.headers['set-cookie']
    );

    const currentRes = await app.inject('GET', '/api/sessions/current', undefined, {
      cookie: 'sid=' + token,
    });
    assert.equal(currentRes.status, 200);
    assert.deepEqual(currentRes.body, {
      signedIn: true,
      email: 'erin@example.com',
      isStaff: true,
    });
  } finally {
    if (originalEnv === undefined) {
      delete process.env.STAFF_ALLOWLIST_FILE;
    } else {
      process.env.STAFF_ALLOWLIST_FILE = originalEnv;
    }
    rmSync(dir, { recursive: true, force: true });
  }
});

test('GET /api/sessions/current returns signedIn:false when no cookie is present', async () => {
  const app = await createApp();

  const res = await app.inject('GET', '/api/sessions/current');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { signedIn: false, email: null, isStaff: false });
});

test('FR-004: staff status reflects the allowlist in effect when the account signs in', async () => {
  const originalEnv = process.env.STAFF_ALLOWLIST_FILE;
  const dir = mkdtempSync(join(tmpdir(), 'staff-allowlist-'));
  const allowlistPath = join(dir, 'staff-allowlist.txt');

  try {
    writeFileSync(allowlistPath, 'frank@example.com\n');
    process.env.STAFF_ALLOWLIST_FILE = allowlistPath;

    const app = await createApp();
    await createUser(app, 'frank@example.com', 'password123', false);

    const res = await app.inject('POST', '/api/sessions', {
      email: 'frank@example.com',
      password: 'password123',
    });

    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, true);
  } finally {
    if (originalEnv === undefined) {
      delete process.env.STAFF_ALLOWLIST_FILE;
    } else {
      process.env.STAFF_ALLOWLIST_FILE = originalEnv;
    }
    rmSync(dir, { recursive: true, force: true });
  }
});

test('FR-004: staff status is revoked when an email is removed from the allowlist and the server restarts', async () => {
  const originalEnv = process.env.STAFF_ALLOWLIST_FILE;
  const dir = mkdtempSync(join(tmpdir(), 'staff-allowlist-'));
  const allowlistPath = join(dir, 'staff-allowlist.txt');

  try {
    writeFileSync(allowlistPath, 'demoted@example.com\n');
    process.env.STAFF_ALLOWLIST_FILE = allowlistPath;

    const app = await createApp();
    await createUser(app, 'demoted@example.com', 'password123', false);

    const firstRes = await app.inject('POST', '/api/sessions', {
      email: 'demoted@example.com',
      password: 'password123',
    });
    assert.equal(firstRes.status, 200);
    assert.equal(firstRes.body.isStaff, true);

    // Simulate a restart: empty the allowlist file, then re-read it via a new createApp()
    // sharing the same store.
    writeFileSync(allowlistPath, '');
    const restartedApp = await createApp({ store: app.store });

    const secondRes = await restartedApp.inject('POST', '/api/sessions', {
      email: 'demoted@example.com',
      password: 'password123',
    });
    assert.equal(secondRes.status, 200);
    assert.equal(secondRes.body.isStaff, false);
  } finally {
    if (originalEnv === undefined) {
      delete process.env.STAFF_ALLOWLIST_FILE;
    } else {
      process.env.STAFF_ALLOWLIST_FILE = originalEnv;
    }
    rmSync(dir, { recursive: true, force: true });
  }
});

test('POST /api/sessions: missing email returns 400 with requireFields message', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/sessions', { password: 'password123' });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: email');
});

test('POST /api/sessions: missing password returns 400 with requireFields message', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/sessions', { email: 'a@example.com' });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: password');
});

test('POST /api/sessions: missing both email and password returns 400 with combined requireFields message', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/sessions', {});
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required fields: email, password');
});

test('renderSignIn: contains the sign-in form fields and button, with no error by default', () => {
  const output = renderSignIn();
  assert.match(output, /<form[^>]*data-signin-form/);
  assert.ok(output.includes('name="email"'));
  assert.ok(output.includes('name="password"'));
  assert.ok(output.includes('type="password"'));
  assert.ok(output.includes('Sign in'));
  assert.ok(!output.includes('class="field-error"'));
});

test('renderSignIn: with an error, contains a generic field-error element with the exact message', () => {
  const output = renderSignIn({ message: 'Incorrect email or password' });
  assert.ok(output.includes('class="field-error"'));
  assert.ok(output.includes('Incorrect email or password'));
});

test('renderSummary: signed in with isStaff shows email, Sign out button, and Staff badge', () => {
  const output = renderSummary({ signedIn: true, email: 'staffer@example.com', isStaff: true });
  assert.ok(output.includes('Signed in as staffer@example.com'));
  assert.match(output, /data-signout[^>]*/);
  assert.ok(output.includes('Sign out'));
  assert.match(output, /class="badge/);
  assert.ok(output.includes('Staff'));
});

test('renderSummary: signed in without isStaff shows no Staff badge', () => {
  const output = renderSummary({ signedIn: true, email: 'regular@example.com', isStaff: false });
  assert.ok(output.includes('Signed in as regular@example.com'));
  assert.ok(!/class="badge/.test(output));
});

test('renderSummary: not signed in shows "Not signed in" with Sign up and Sign in links', () => {
  const output = renderSummary({ signedIn: false, email: null, isStaff: false });
  assert.ok(output.includes('Not signed in'));
  assert.match(output, /<a[^>]*href="#"[^>]*>Sign up<\/a>/);
  assert.match(output, /<a[^>]*href="#"[^>]*>Sign in<\/a>/);
});

test('renderSummary: undefined session is treated as not signed in', () => {
  const output = renderSummary(undefined);
  assert.ok(output.includes('Not signed in'));
});

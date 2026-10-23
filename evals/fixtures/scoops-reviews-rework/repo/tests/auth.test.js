import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  validateSignup,
  validateSignin,
  renderAccount,
} from '../public/features/auth.js';

function getCookie(res, name) {
  const raw = res.headers['set-cookie'] || res.headers['Set-Cookie'];
  if (!raw) return undefined;
  const list = Array.isArray(raw) ? raw : [raw];
  for (const entry of list) {
    const match = entry.match(new RegExp(`^${name}=([^;]*)`));
    if (match && match[1]) return match[1];
  }
  return undefined;
}

function cookieHeader(sid) {
  return { cookie: `sid=${sid}` };
}

// ---------- POST /api/auth/signup ----------

test('signup: creates member, sets sid cookie, returns 201 with member fields', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'Alice@Example.com',
    password: 'password123',
    displayName: 'Alice',
  });
  assert.equal(res.status, 201);
  assert.ok(res.body.member);
  assert.equal(res.body.member.email, 'alice@example.com');
  assert.equal(res.body.member.displayName, 'Alice');
  assert.ok(res.body.member.id);
  assert.ok(res.body.member.createdAt);
  const sid = getCookie(res, 'sid');
  assert.ok(sid, 'expected sid cookie to be set');

  const raw = res.headers['set-cookie'] || res.headers['Set-Cookie'];
  const cookieStr = Array.isArray(raw) ? raw[0] : raw;
  assert.match(cookieStr, /HttpOnly/);
  assert.match(cookieStr, /Max-Age=86400/);
});

test('signup: missing fields returns 400 with error', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signup', {
    email: '',
    password: '',
    displayName: '',
  });
  assert.equal(res.status, 400);
  assert.ok(res.body.error);
});

test('signup: password shorter than 8 characters returns 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'bob@example.com',
    password: 'short',
    displayName: 'Bobby',
  });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Password must be at least 8 characters');
});

test('signup: displayName too short returns 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'carl@example.com',
    password: 'password123',
    displayName: 'C',
  });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Display name must be between 2 and 30 characters');
});

test('signup: displayName too long returns 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'dan@example.com',
    password: 'password123',
    displayName: 'x'.repeat(31),
  });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Display name must be between 2 and 30 characters');
});

test('signup: duplicate email (case-insensitive) returns 400', async () => {
  const app = await createApp();
  await app.inject('POST', '/api/auth/signup', {
    email: 'eve@example.com',
    password: 'password123',
    displayName: 'Eve',
  });
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'EVE@example.com',
    password: 'password123',
    displayName: 'EveTwo',
  });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Email is already registered');
});

test('signup: duplicate displayName returns 400', async () => {
  const app = await createApp();
  await app.inject('POST', '/api/auth/signup', {
    email: 'frank@example.com',
    password: 'password123',
    displayName: 'Frankie',
  });
  const res = await app.inject('POST', '/api/auth/signup', {
    email: 'frank2@example.com',
    password: 'password123',
    displayName: 'Frankie',
  });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Display name is already taken');
});

// ---------- POST /api/auth/signin ----------

test('signin: correct credentials sets sid cookie and returns 200 with member', async () => {
  const app = await createApp();
  await app.inject('POST', '/api/auth/signup', {
    email: 'gina@example.com',
    password: 'password123',
    displayName: 'Gina',
  });
  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'gina@example.com',
    password: 'password123',
  });
  assert.equal(res.status, 200);
  assert.equal(res.body.member.email, 'gina@example.com');
  assert.equal(res.body.member.displayName, 'Gina');
  assert.ok(getCookie(res, 'sid'));
});

test('signin: unknown email returns 401 with error', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'nobody@example.com',
    password: 'password123',
  });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password');
});

test('signin: wrong password returns 401 with error', async () => {
  const app = await createApp();
  await app.inject('POST', '/api/auth/signup', {
    email: 'hank@example.com',
    password: 'password123',
    displayName: 'Hank',
  });
  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'hank@example.com',
    password: 'wrongpassword',
  });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password');
});

test('signin: missing fields returns 400', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signin', {
    email: '',
    password: '',
  });
  assert.equal(res.status, 400);
  assert.ok(res.body.error);
});

// ---------- GET /api/auth/me ----------

test('me: signed-in session returns member and isStaff false by default', async () => {
  const app = await createApp();
  const signupRes = await app.inject('POST', '/api/auth/signup', {
    email: 'ivy@example.com',
    password: 'password123',
    displayName: 'Ivy',
  });
  const sid = getCookie(signupRes, 'sid');
  const res = await app.inject('GET', '/api/auth/me', undefined, cookieHeader(sid));
  assert.equal(res.status, 200);
  assert.ok(res.body.member);
  assert.equal(res.body.member.id, signupRes.body.member.id);
  assert.equal(res.body.member.email, 'ivy@example.com');
  assert.equal(res.body.member.displayName, 'Ivy');
  assert.equal(res.body.isStaff, false);
});

test('me: no cookie returns null member and isStaff false', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/auth/me');
  assert.equal(res.status, 200);
  assert.equal(res.body.member, null);
  assert.equal(res.body.isStaff, false);
});

test('me: invalid/unknown sid returns null member and isStaff false', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/auth/me', undefined, cookieHeader('nonexistent-session-id'));
  assert.equal(res.status, 200);
  assert.equal(res.body.member, null);
  assert.equal(res.body.isStaff, false);
});

test('me: expired session (older than 24h) returns null member', async () => {
  const app = await createApp();
  const signupRes = await app.inject('POST', '/api/auth/signup', {
    email: 'jack@example.com',
    password: 'password123',
    displayName: 'Jack',
  });
  const sid = getCookie(signupRes, 'sid');

  const sessions = app.store.collection('sessions');
  const session = sessions.get(sid);
  sessions.update(sid, { expiresAt: new Date(Date.now() - 1000).toISOString() });
  assert.ok(session);

  const res = await app.inject('GET', '/api/auth/me', undefined, cookieHeader(sid));
  assert.equal(res.status, 200);
  assert.equal(res.body.member, null);
  assert.equal(res.body.isStaff, false);
});

// ---------- POST /api/auth/signout ----------

test('signout: removes session, clears cookie, returns 200 empty object', async () => {
  const app = await createApp();
  const signupRes = await app.inject('POST', '/api/auth/signup', {
    email: 'kate@example.com',
    password: 'password123',
    displayName: 'Kate',
  });
  const sid = getCookie(signupRes, 'sid');

  const res = await app.inject('POST', '/api/auth/signout', undefined, cookieHeader(sid));
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  const raw = res.headers['set-cookie'] || res.headers['Set-Cookie'];
  const cookieStr = Array.isArray(raw) ? raw[0] : raw;
  assert.match(cookieStr, /sid=;/);
  assert.match(cookieStr, /Max-Age=0/);

  assert.equal(app.store.collection('sessions').get(sid), undefined);

  const meRes = await app.inject('GET', '/api/auth/me', undefined, cookieHeader(sid));
  assert.equal(meRes.body.member, null);
});

test('signout: with no active session still returns 200 and clears cookie', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signout');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});
});

// ---------- validateSignup ----------

test('validateSignup: returns {} for valid input', () => {
  const errors = validateSignup({
    email: 'test@example.com',
    password: 'password123',
    displayName: 'Tester',
  });
  assert.deepEqual(errors, {});
});

test('validateSignup: missing email', () => {
  const errors = validateSignup({ email: '', password: 'password123', displayName: 'Tester' });
  assert.equal(errors.email, 'Email is required');
});

test('validateSignup: missing password', () => {
  const errors = validateSignup({ email: 'a@b.com', password: '', displayName: 'Tester' });
  assert.equal(errors.password, 'Password is required');
});

test('validateSignup: short password', () => {
  const errors = validateSignup({ email: 'a@b.com', password: 'short', displayName: 'Tester' });
  assert.equal(errors.password, 'Password must be at least 8 characters');
});

test('validateSignup: missing displayName', () => {
  const errors = validateSignup({ email: 'a@b.com', password: 'password123', displayName: '' });
  assert.equal(errors.displayName, 'Display name is required');
});

test('validateSignup: displayName out of range', () => {
  const tooShort = validateSignup({ email: 'a@b.com', password: 'password123', displayName: 'X' });
  assert.equal(tooShort.displayName, 'Display name must be between 2 and 30 characters');

  const tooLong = validateSignup({
    email: 'a@b.com',
    password: 'password123',
    displayName: 'x'.repeat(31),
  });
  assert.equal(tooLong.displayName, 'Display name must be between 2 and 30 characters');
});

// ---------- validateSignin ----------

test('validateSignin: returns {} for valid input', () => {
  assert.deepEqual(validateSignin({ email: 'a@b.com', password: 'password123' }), {});
});

test('validateSignin: missing email and password', () => {
  const errors = validateSignin({ email: '', password: '' });
  assert.equal(errors.email, 'Email is required');
  assert.equal(errors.password, 'Password is required');
});

// ---------- renderAccount ----------

test('renderAccount: signed-out renders both forms with expected fields', () => {
  const output = renderAccount({ member: null, isStaff: false });
  assert.match(output, /id="signup-form"/);
  assert.match(output, /id="signin-form"/);
  assert.match(output, /name="email"/);
  assert.match(output, /name="password"/);
  assert.match(output, /name="displayName"/);
  assert.match(output, />Sign Up</);
  assert.match(output, />Sign In</);
});

test('renderAccount: signed-out renders field errors', () => {
  const output = renderAccount({
    member: null,
    isStaff: false,
    signupErrors: { email: 'Email is already registered' },
    signinErrors: { form: 'Invalid email or password' },
  });
  assert.match(output, /class="error"/);
  assert.ok(output.includes('Email is already registered'));
  assert.ok(output.includes('Invalid email or password'));
});

test('renderAccount: signed-in renders display name and signout button', () => {
  const output = renderAccount({ member: { id: '1', email: 'a@b.com', displayName: 'Alice' }, isStaff: false });
  assert.ok(output.includes('Signed in as Alice'));
  assert.match(output, /id="signout-button"/);
  assert.match(output, />Sign Out</);
  assert.ok(!output.includes('>Staff<'));
});

test('renderAccount: escapes HTML-unsafe display names', () => {
  const output = renderAccount({
    member: { id: '1', email: 'a@b.com', displayName: '<script>alert(1)</script>' },
    isStaff: false,
  });
  assert.ok(!output.includes('<script>alert(1)</script>'));
  assert.ok(output.includes('Signed in as '));
});

test('renderAccount: signed-in staff member shows Staff badge', () => {
  const output = renderAccount({ member: { id: '1', email: 'a@b.com', displayName: 'Alice' }, isStaff: true });
  assert.match(output, />Staff</);
});

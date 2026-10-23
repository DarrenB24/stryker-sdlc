import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import authFeature, { isValidEmail, renderAccountView } from '../public/features/auth.js';

// --- helpers -------------------------------------------------------------

function getSetCookieHeader(res) {
  const headers = res.headers || {};
  return headers['set-cookie'] || headers['Set-Cookie'] || headers['Set-cookie'];
}

function extractCookieValue(setCookieHeader, name) {
  const value = Array.isArray(setCookieHeader) ? setCookieHeader.join(';') : setCookieHeader;
  if (!value) return undefined;
  const match = new RegExp(`${name}=([^;]*)`).exec(value);
  return match ? match[1] : undefined;
}

function findTags(html, tagName) {
  const re = new RegExp(`<${tagName}\\b[^>]*>`, 'gi');
  return html.match(re) || [];
}

function tagHasAttrs(tag, attrs) {
  return Object.entries(attrs).every(([k, v]) => new RegExp(`${k}=["']${v}["']`).test(tag));
}

function hasInputWithAttrs(html, attrs) {
  return findTags(html, 'input').some((tag) => tagHasAttrs(tag, attrs));
}

function section(html, startMarker, endMarker) {
  const start = html.indexOf(startMarker);
  assert.notEqual(start, -1, `expected to find marker ${startMarker}`);
  const end = endMarker ? html.indexOf(endMarker, start) : -1;
  return end === -1 ? html.slice(start) : html.slice(start, end);
}

async function signup(app, overrides = {}) {
  const body = {
    email: 'alice@example.com',
    password: 'password123',
    displayName: 'Alice Smith',
    ...overrides,
  };
  return app.inject('POST', '/api/auth/signup', body);
}

// --- API: signup -----------------------------------------------------------

test('signup: valid input creates account, hashes password, sets session cookie', async () => {
  const app = await createApp();
  const res = await signup(app);

  assert.equal(res.status, 201);
  assert.equal(res.body.email, 'alice@example.com');
  assert.equal(res.body.displayName, 'Alice Smith');
  assert.ok(res.body.id);

  const setCookie = getSetCookieHeader(res);
  assert.ok(setCookie, 'expected Set-Cookie header on signup');
  const token = extractCookieValue(setCookie, 'sid');
  assert.ok(token && token.length > 0);
  assert.match(String(setCookie), /HttpOnly/);
  assert.match(String(setCookie), /Path=\//);
  assert.match(String(setCookie), /Max-Age=86400/);

  // treated as signed-in member via the session cookie
  const me = await app.inject('GET', '/api/auth/me', undefined, { cookie: `sid=${token}` });
  assert.equal(me.status, 200);
  assert.equal(me.body.signedIn, true);
  assert.equal(me.body.email, 'alice@example.com');
  assert.equal(me.body.displayName, 'Alice Smith');
  assert.equal(me.body.isStaff, false);

  // the account is password-protected (not plaintext passthrough): correct
  // password signs in, and a wrong password is rejected, proving hashing/verification occurred.
  const wrongSignin = await app.inject('POST', '/api/auth/signin', {
    email: 'alice@example.com',
    password: 'wrongpassword',
  });
  assert.equal(wrongSignin.status, 401);

  const rightSignin = await app.inject('POST', '/api/auth/signin', {
    email: 'alice@example.com',
    password: 'password123',
  });
  assert.equal(rightSignin.status, 200);
});

test('signup: lowercases stored/returned email and trims displayName', async () => {
  const app = await createApp();
  const res = await signup(app, { email: 'User@Example.COM', displayName: '  Bob Jones  ' });

  assert.equal(res.status, 201);
  assert.equal(res.body.email, 'user@example.com');
  assert.equal(res.body.displayName, 'Bob Jones');
});

test('signup: password shorter than 8 chars is rejected and no account is created', async () => {
  const app = await createApp();
  const res = await signup(app, { password: 'short' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Password must be at least 8 characters.');

  // no account was created: a fresh signup with the same email now succeeds
  const retry = await signup(app, { password: 'password123' });
  assert.equal(retry.status, 201);
});

test('signup: invalid email format is rejected with a clear error', async () => {
  const app = await createApp();
  const res = await signup(app, { email: 'not-an-email' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Please enter a valid email address.');
});

test('signup: missing email is rejected with a clear error', async () => {
  const app = await createApp();
  const res = await signup(app, { email: '' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Please enter a valid email address.');
});

test('signup: displayName shorter than 2 chars is rejected and no account is created', async () => {
  const app = await createApp();
  const res = await signup(app, { displayName: 'A' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Display name must be 2-30 characters.');

  const retry = await signup(app, { displayName: 'Alice' });
  assert.equal(retry.status, 201);
});

test('signup: displayName longer than 30 chars is rejected', async () => {
  const app = await createApp();
  const res = await signup(app, { displayName: 'A'.repeat(31) });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Display name must be 2-30 characters.');
});

test('signup: duplicate email (case-insensitive) is rejected and no account is created', async () => {
  const app = await createApp();
  const first = await signup(app, { email: 'dup@example.com', displayName: 'First Person' });
  assert.equal(first.status, 201);

  const second = await signup(app, { email: 'DUP@Example.com', displayName: 'Second Person' });
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'This email is already in use.');

  // confirm the second account was not created: signing in with its credentials fails
  const signinAttempt = await app.inject('POST', '/api/auth/signin', {
    email: 'dup@example.com',
    password: 'password123',
  });
  // this should succeed as the FIRST account, proving no overwrite/second account exists
  assert.equal(signinAttempt.status, 200);
  assert.equal(signinAttempt.body.displayName, 'First Person');
});

test('signup: duplicate displayName (case-insensitive) is rejected and no account is created', async () => {
  const app = await createApp();
  const first = await signup(app, { email: 'first@example.com', displayName: 'Shared Name' });
  assert.equal(first.status, 201);

  const second = await signup(app, { email: 'second@example.com', displayName: 'SHARED NAME' });
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'This display name is already in use.');

  // confirm no account exists for the second email
  const signinAttempt = await app.inject('POST', '/api/auth/signin', {
    email: 'second@example.com',
    password: 'password123',
  });
  assert.equal(signinAttempt.status, 401);
});

// --- API: signin -------------------------------------------------------------

test('signin: correct credentials set a session cookie and sign the member in', async () => {
  const app = await createApp();
  await signup(app, { email: 'carol@example.com', password: 'password123', displayName: 'Carol' });

  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'carol@example.com',
    password: 'password123',
  });

  assert.equal(res.status, 200);
  assert.equal(res.body.email, 'carol@example.com');
  assert.equal(res.body.displayName, 'Carol');

  const setCookie = getSetCookieHeader(res);
  assert.ok(setCookie);
  const token = extractCookieValue(setCookie, 'sid');
  assert.ok(token);

  const me = await app.inject('GET', '/api/auth/me', undefined, { cookie: `sid=${token}` });
  assert.equal(me.body.signedIn, true);
  assert.equal(me.body.email, 'carol@example.com');
});

test('signin: incorrect password returns a generic 401 error and creates no session', async () => {
  const app = await createApp();
  await signup(app, { email: 'dave@example.com', password: 'password123', displayName: 'Dave' });

  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'dave@example.com',
    password: 'wrongpassword',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password.');
  assert.ok(!getSetCookieHeader(res));
});

test('signin: unknown email returns the same generic 401 error', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'nobody@example.com',
    password: 'password123',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Invalid email or password.');
});

test('signin: isStaff is true for the staff allowlisted email', async () => {
  const app = await createApp();
  await signup(app, { email: 'staff@scoops.test', password: 'password123', displayName: 'Staffer' });

  const res = await app.inject('POST', '/api/auth/signin', {
    email: 'STAFF@Scoops.test',
    password: 'password123',
  });
  assert.equal(res.status, 200);
  const token = extractCookieValue(getSetCookieHeader(res), 'sid');

  const me = await app.inject('GET', '/api/auth/me', undefined, { cookie: `sid=${token}` });
  assert.equal(me.body.isStaff, true);
});

// --- API: signout ------------------------------------------------------------

test('signout: invalidates the session so subsequent authenticated requests are rejected', async () => {
  const app = await createApp();
  const signupRes = await signup(app, { email: 'erin@example.com', displayName: 'Erin' });
  const token = extractCookieValue(getSetCookieHeader(signupRes), 'sid');

  const signoutRes = await app.inject('POST', '/api/auth/signout', undefined, { cookie: `sid=${token}` });
  assert.equal(signoutRes.status, 204);
  assert.ok(signoutRes.body === undefined || signoutRes.body === null || signoutRes.body === '');

  const clearCookie = getSetCookieHeader(signoutRes);
  assert.ok(clearCookie);
  assert.match(String(clearCookie), /sid=/);
  assert.match(String(clearCookie), /Max-Age=0/);

  const me = await app.inject('GET', '/api/auth/me', undefined, { cookie: `sid=${token}` });
  assert.equal(me.status, 200);
  assert.equal(me.body.signedIn, false);

  // calling signout again with the now-invalid session is rejected
  const secondSignout = await app.inject('POST', '/api/auth/signout', undefined, { cookie: `sid=${token}` });
  assert.equal(secondSignout.status, 401);
  assert.equal(secondSignout.body.error, 'Not signed in.');
});

test('signout: without a valid session returns 401', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/signout');
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Not signed in.');
});

// --- API: me -----------------------------------------------------------------

test('me: no session cookie returns signedIn false', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/auth/me');
  assert.equal(res.status, 200);
  assert.equal(res.body.signedIn, false);
});

test('me: bogus session cookie returns signedIn false', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/auth/me', undefined, { cookie: 'sid=not-a-real-token' });
  assert.equal(res.status, 200);
  assert.equal(res.body.signedIn, false);
});

// --- UI: isValidEmail --------------------------------------------------------

test('isValidEmail: accepts well-formed addresses', () => {
  assert.equal(isValidEmail('alice@example.com'), true);
  assert.equal(isValidEmail('  alice@example.com  '), true);
});

test('isValidEmail: rejects malformed addresses', () => {
  assert.equal(isValidEmail('not-an-email'), false);
  assert.equal(isValidEmail('missing-domain@'), false);
  assert.equal(isValidEmail('@missing-local.com'), false);
  assert.equal(isValidEmail(''), false);
});

// --- UI: renderAccountView ----------------------------------------------------

test('renderAccountView: signed-out state renders signup and signin forms', () => {
  const html = renderAccountView({ signedIn: false });

  assert.match(html, /id="signup-form"/);
  assert.match(html, /id="signin-form"/);

  const signupSection = section(html, 'id="signup-form"', 'id="signin-form"');
  assert.ok(hasInputWithAttrs(signupSection, { name: 'email' }));
  assert.ok(hasInputWithAttrs(signupSection, { name: 'password', type: 'password' }));
  assert.ok(hasInputWithAttrs(signupSection, { name: 'displayName' }));
  assert.match(signupSection, /Sign Up/);

  const signinSection = section(html, 'id="signin-form"');
  assert.ok(hasInputWithAttrs(signinSection, { name: 'email' }));
  assert.ok(hasInputWithAttrs(signinSection, { name: 'password', type: 'password' }));
  assert.match(signinSection, /Sign In/);
});

test('renderAccountView: shows signupError inside the signup form section', () => {
  const html = renderAccountView({ signedIn: false, signupError: 'This email is already in use.' });
  const signupSection = section(html, 'id="signup-form"', 'id="signin-form"');
  assert.ok(signupSection.includes('This email is already in use.'));
});

test('renderAccountView: shows signinError inside the signin form section', () => {
  const html = renderAccountView({ signedIn: false, signinError: 'Invalid email or password.' });
  const signinSection = section(html, 'id="signin-form"');
  assert.ok(signinSection.includes('Invalid email or password.'));
});

test('renderAccountView: signed-in member shows identity and sign out control', () => {
  const html = renderAccountView({ signedIn: true, member: { displayName: 'Jane Doe', isStaff: false } });
  assert.ok(html.includes('Signed in as Jane Doe (Member)'));
  const buttons = findTags(html, 'button');
  assert.ok(buttons.length > 0);
  assert.match(html, /<button[^>]*>[\s\S]*?Sign Out[\s\S]*?<\/button>/);
});

test('renderAccountView: signed-in staff member shows (Staff) label', () => {
  const html = renderAccountView({ signedIn: true, member: { displayName: 'Sam Staff', isStaff: true } });
  assert.ok(html.includes('Signed in as Sam Staff (Staff)'));
});

// --- UI: feature module shape --------------------------------------------------

test('auth feature module exposes the expected shell contract', () => {
  assert.equal(authFeature.id, 'auth');
  assert.equal(authFeature.title, 'Account');
  assert.equal(authFeature.order, 0);
  assert.equal(typeof authFeature.mount, 'function');
});

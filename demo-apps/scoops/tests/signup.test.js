import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createApp } from '../server.js';
import { isEmailStaff, loadStaffAllowlist, DEFAULT_ALLOWLIST_FILE } from '../routes/signup.js';
import { renderForm, fieldForError } from '../public/features/signup.js';

function writeTempAllowlist(lines) {
  const filePath = path.join(os.tmpdir(), `staff-allowlist-${Date.now()}-${Math.random().toString(36).slice(2)}.txt`);
  fs.writeFileSync(filePath, lines);
  return filePath;
}

function clearAllowlistEnv() {
  delete process.env.STAFF_ALLOWLIST_FILE;
}

// --- FR-001: successful sign-up ---

test('FR-001 creates an account, sets staff status from allowlist, and starts a session on valid sign-up', async () => {
  const allowlistPath = writeTempAllowlist('staff@example.com\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'staff@example.com', password: 'longenough' });

    assert.equal(res.status, 200);
    assert.equal(typeof res.body.accountId, 'string');
    assert.equal(res.body.isStaff, true);

    const setCookie = res.headers['Set-Cookie'] ?? res.headers['set-cookie'];
    assert.ok(setCookie, 'expected a Set-Cookie header to be set');
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-001 creates a regular (non-staff) account when email is not on the allowlist', async () => {
  const allowlistPath = writeTempAllowlist('someoneelse@example.com\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'member@example.com', password: 'longenough' });

    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, false);
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-001 rejects an already-registered email regardless of case with 400 and clear error message', async () => {
  clearAllowlistEnv();
  const app = await createApp();
  const first = await app.inject('POST', '/api/accounts', { email: 'Dup@Example.com', password: 'longenough' });
  assert.equal(first.status, 200);

  const second = await app.inject('POST', '/api/accounts', { email: 'dup@example.com', password: 'anotherpass' });
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'Email already registered');
});

test('FR-001 rejects a password shorter than the minimum length with 400 and clear error message', async () => {
  clearAllowlistEnv();
  const app = await createApp();
  const res = await app.inject('POST', '/api/accounts', { email: 'shortpass@example.com', password: 'short' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Password must be at least 8 characters');
});

test('FR-001 rejects a malformed email with 400 and clear error message', async () => {
  clearAllowlistEnv();
  const app = await createApp();
  const res = await app.inject('POST', '/api/accounts', { email: 'not-an-email', password: 'longenough' });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid email');
});

test('FR-001 rejects missing email or password fields with 400', async () => {
  clearAllowlistEnv();
  const app = await createApp();
  const resNoEmail = await app.inject('POST', '/api/accounts', { password: 'longenough' });
  assert.equal(resNoEmail.status, 400);

  const resNoPassword = await app.inject('POST', '/api/accounts', { email: 'missing@example.com' });
  assert.equal(resNoPassword.status, 400);
});

// --- FR-004: staff allowlist behaviour ---

test('FR-004 grants staff privileges for an email listed on the allowlist at sign-up', async () => {
  const allowlistPath = writeTempAllowlist('staffer@example.com\nother@example.com\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'staffer@example.com', password: 'longenough' });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, true);
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-004 treats an email not on the allowlist as a regular member with no staff privileges', async () => {
  const allowlistPath = writeTempAllowlist('staffer@example.com\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'regular@example.com', password: 'longenough' });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, false);
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-004 starts the server successfully with no staff accounts when the allowlist file is missing', async () => {
  process.env.STAFF_ALLOWLIST_FILE = path.join(os.tmpdir(), `does-not-exist-${Date.now()}.txt`);
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'anyone@example.com', password: 'longenough' });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, false);
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-004 starts the server successfully with no staff accounts when the allowlist file is empty', async () => {
  const allowlistPath = writeTempAllowlist('');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'anyone@example.com', password: 'longenough' });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, false);
  } finally {
    clearAllowlistEnv();
  }
});

test('FR-004 ignores blank lines in the allowlist file and still matches listed emails case-insensitively', async () => {
  const allowlistPath = writeTempAllowlist('\n  Staff@Example.com  \n\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', { email: 'staff@example.com', password: 'longenough' });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, true);
  } finally {
    clearAllowlistEnv();
  }
});

// --- loadStaffAllowlist / isEmailStaff direct unit tests ---

test('FR-004 loadStaffAllowlist returns a Set of trimmed, lower-cased emails from the file', () => {
  const allowlistPath = writeTempAllowlist('One@Example.com\n  two@example.com  \n\nthree@example.com\n');
  const result = loadStaffAllowlist(allowlistPath);
  assert.ok(result instanceof Set);
  assert.ok(result.has('one@example.com'));
  assert.ok(result.has('two@example.com'));
  assert.ok(result.has('three@example.com'));
  assert.equal(result.size, 3);
});

test('FR-004 loadStaffAllowlist returns an empty Set and does not throw when the file is missing', () => {
  const missingPath = path.join(os.tmpdir(), `missing-allowlist-${Date.now()}.txt`);
  assert.doesNotThrow(() => {
    const result = loadStaffAllowlist(missingPath);
    assert.ok(result instanceof Set);
    assert.equal(result.size, 0);
  });
});

test('FR-004 loadStaffAllowlist returns an empty Set and does not throw when the file is empty', () => {
  const allowlistPath = writeTempAllowlist('');
  assert.doesNotThrow(() => {
    const result = loadStaffAllowlist(allowlistPath);
    assert.ok(result instanceof Set);
    assert.equal(result.size, 0);
  });
});

test('FR-004 isEmailStaff returns false before any register() call (default empty Set)', () => {
  assert.equal(isEmailStaff('nobody@example.com'), false);
});

test('FR-004 isEmailStaff matches case-insensitively and trims whitespace', async () => {
  const allowlistPath = writeTempAllowlist('matched@example.com\n');
  process.env.STAFF_ALLOWLIST_FILE = allowlistPath;
  try {
    await createApp();
    assert.equal(isEmailStaff('  Matched@Example.com  '), true);
    assert.equal(isEmailStaff('unmatched@example.com'), false);
  } finally {
    clearAllowlistEnv();
  }
});

test('DEFAULT_ALLOWLIST_FILE is an absolute path ending in data/staff-allowlist.txt', () => {
  assert.ok(path.isAbsolute(DEFAULT_ALLOWLIST_FILE));
  assert.ok(DEFAULT_ALLOWLIST_FILE.endsWith(path.join('data', 'staff-allowlist.txt')));
});

// --- UI pure helpers: fieldForError ---

test('UI fieldForError maps the password-length message to "password"', () => {
  assert.equal(fieldForError('Password must be at least 8 characters'), 'password');
});

test('UI fieldForError maps "Email already registered" to "email"', () => {
  assert.equal(fieldForError('Email already registered'), 'email');
});

test('UI fieldForError maps "Invalid email" to "email"', () => {
  assert.equal(fieldForError('Invalid email'), 'email');
});

test('UI fieldForError falls back to "email" for an unrecognized message', () => {
  assert.equal(fieldForError('Something unexpected happened'), 'email');
});

// --- UI pure helpers: renderForm ---

test('UI renderForm always includes the required field markers and labels', () => {
  const out = renderForm({});
  assert.ok(out.includes('Sign up'));
  assert.ok(out.includes('Email'));
  assert.ok(out.includes('name="email"'));
  assert.ok(out.includes('type="text"'));
  assert.ok(out.includes('Password'));
  assert.ok(out.includes('name="password"'));
  assert.ok(out.includes('type="password"'));
  assert.ok(out.includes('at least 8 characters'));
  assert.ok(out.includes('Create account'));
});

test('UI renderForm with no errors omits data-field markers', () => {
  const out = renderForm({});
  assert.ok(!out.includes('data-field="email"'));
  assert.ok(!out.includes('data-field="password"'));
});

test('UI renderForm with errors.email set includes the email data-field marker and message text', () => {
  const out = renderForm({ email: 'Invalid email' });
  assert.ok(out.includes('data-field="email"'));
  assert.ok(out.includes('Invalid email'));
  assert.ok(!out.includes('data-field="password"'));
});

test('UI renderForm with errors.password set includes the password data-field marker and message text', () => {
  const out = renderForm({ password: 'Password must be at least 8 characters' });
  assert.ok(out.includes('data-field="password"'));
  assert.ok(out.includes('Password must be at least 8 characters'));
  assert.ok(!out.includes('data-field="email"'));
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import accountsCreateFeature, {
  renderAccountsForm,
  renderAccountsTable,
} from '../public/features/accounts-create.js';

async function makeUser(app, { email, role, active = true, password = 'longenoughpassword1' }) {
  const passwordHash = hashPassword(password);
  const user = app.store.collection('users').insert({
    email,
    passwordHash,
    passwordSalt: passwordHash.split(':')[1],
    role,
    active,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  return user;
}

async function makeSession(app, user) {
  const { cookie } = startSession(app.store, user.id);
  return { cookie };
}

async function makeSupervisor(app) {
  const user = await makeUser(app, { email: 'supervisor@example.com', role: 'supervisor' });
  const headers = await makeSession(app, user);
  return { user, headers };
}

test('FR-003: supervisor creates an account with unique email, >=12 char password, valid role -> 201 active account, password never returned', async () => {
  const app = await createApp();
  const { headers } = await makeSupervisor(app);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'newtech@example.com', password: 'supersecretpw123', role: 'technician' },
    headers
  );

  assert.equal(res.status, 201);
  assert.ok(res.body.user);
  assert.equal(res.body.user.email, 'newtech@example.com');
  assert.equal(res.body.user.role, 'technician');
  assert.equal(res.body.user.active, true);
  assert.ok(res.body.user.id);
  assert.ok(res.body.user.createdAt);
  assert.equal(res.body.user.passwordHash, undefined);
  assert.equal(res.body.user.passwordSalt, undefined);

  const stored = app.store.collection('users').get(res.body.user.id);
  assert.equal(stored.active, true);
  assert.equal(stored.failedSignInCount, 0);
  assert.ok(stored.passwordHash.startsWith('scrypt:'));
});

test('FR-003: duplicate email is refused with 400 naming the email field and uniqueness rule', async () => {
  const app = await createApp();
  const { headers } = await makeSupervisor(app);

  await makeUser(app, { email: 'dupe@example.com', role: 'technician' });

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'dupe@example.com', password: 'supersecretpw123', role: 'technician' },
    headers
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'email already in use');
});

test('FR-003: password shorter than 12 characters is refused with 400 naming the password field and length rule', async () => {
  const app = await createApp();
  const { headers } = await makeSupervisor(app);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'shortpw@example.com', password: 'short1', role: 'technician' },
    headers
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'password must be at least 12 characters');
});

test('FR-003: role outside the four defined roles is refused with 400 naming the role field', async () => {
  const app = await createApp();
  const { headers } = await makeSupervisor(app);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'badrole@example.com', password: 'supersecretpw123', role: 'manager' },
    headers
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'role must be one of technician, or_coordinator, supervisor, auditor');
});

test('FR-003: missing required fields are refused with 400', async () => {
  const app = await createApp();
  const { headers } = await makeSupervisor(app);

  const res = await app.inject('POST', '/api/users', { email: 'missingfields@example.com' }, headers);

  assert.equal(res.status, 400);
  assert.match(res.body.error, /Missing required field/);
});

test('FR-003/FR-006: non-supervisor signed-in user attempting to create an account is refused with 403 and the attempt is audited', async () => {
  const app = await createApp();
  const technician = await makeUser(app, { email: 'tech@example.com', role: 'technician' });
  const headers = await makeSession(app, technician);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'newperson@example.com', password: 'supersecretpw123', role: 'technician' },
    headers
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const auditRows = app.store.collection('audit').all({ action: 'create_user_denied' });
  assert.equal(auditRows.length, 1);
  assert.equal(auditRows[0].actorId, technician.id);
  assert.equal(auditRows[0].entityType, 'user');
  assert.equal(auditRows[0].entityId, null);
});

test('FR-003/FR-006: unauthenticated request to create an account is refused with 403 and audited with no actor', async () => {
  const app = await createApp();

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'anon@example.com', password: 'supersecretpw123', role: 'technician' },
    {}
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const auditRows = app.store.collection('audit').all({ action: 'create_user_denied' });
  assert.equal(auditRows.length, 1);
  assert.equal(auditRows[0].actorId, null);
});

test('FR-006: signed-in auditor attempting to create an account is refused with 403', async () => {
  const app = await createApp();
  const auditor = await makeUser(app, { email: 'auditor@example.com', role: 'auditor' });
  const headers = await makeSession(app, auditor);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'someone@example.com', password: 'supersecretpw123', role: 'technician' },
    headers
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-006: a request carrying an unknown role is refused with 403 rather than granted access', async () => {
  const app = await createApp();
  const weirdRoleUser = await makeUser(app, { email: 'weird@example.com', role: 'not_a_real_role' });
  const headers = await makeSession(app, weirdRoleUser);

  const res = await app.inject(
    'POST',
    '/api/users',
    { email: 'someone2@example.com', password: 'supersecretpw123', role: 'technician' },
    headers
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-006: GET /api/users is refused with 403 for a non-supervisor signed-in user', async () => {
  const app = await createApp();
  const technician = await makeUser(app, { email: 'tech2@example.com', role: 'technician' });
  const headers = await makeSession(app, technician);

  const res = await app.inject('GET', '/api/users', undefined, headers);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-006: GET /api/users denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const technician = await makeUser(app, { email: 'tech3@example.com', role: 'technician' });
  const headers = await makeSession(app, technician);

  const res = await app.inject('GET', '/api/users', undefined, headers);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const auditRows = app.store.collection('audit').all({ action: 'list_users_denied' });
  assert.equal(auditRows.length, 1);
  assert.equal(auditRows[0].actorId, technician.id);
  assert.equal(auditRows[0].entityType, 'user');
});

test('FR-006: GET /api/users is refused with 403 for an unauthenticated request', async () => {
  const app = await createApp();

  const res = await app.inject('GET', '/api/users', undefined, {});

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-006: GET /api/users returns 200 listing every account, active and inactive, for a supervisor', async () => {
  const app = await createApp();
  const { headers, user: supervisor } = await makeSupervisor(app);
  const activeUser = await makeUser(app, { email: 'active@example.com', role: 'technician', active: true });
  const inactiveUser = await makeUser(app, { email: 'inactive@example.com', role: 'technician', active: false });

  const res = await app.inject('GET', '/api/users', undefined, headers);

  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.users));

  const emails = res.body.users.map((u) => u.email);
  assert.ok(emails.includes(supervisor.email));
  assert.ok(emails.includes(activeUser.email));
  assert.ok(emails.includes(inactiveUser.email));

  const inactiveEntry = res.body.users.find((u) => u.email === 'inactive@example.com');
  assert.equal(inactiveEntry.active, false);
  assert.equal(inactiveEntry.passwordHash, undefined);
  assert.equal(inactiveEntry.passwordSalt, undefined);

  const activeEntry = res.body.users.find((u) => u.email === 'active@example.com');
  assert.equal(activeEntry.active, true);
});

test('UI renderAccountsForm: empty errors renders the form fields and no error messages', () => {
  const html = renderAccountsForm();
  assert.match(html, /<form id="create-account-form">/);
  assert.match(html, /<input[^>]*name="email"[^>]*type="email"/);
  assert.match(html, /<input[^>]*name="password"[^>]*type="password"/);
  assert.match(html, /<select name="role">/);
  assert.match(html, /<option value="technician">Technician<\/option>/);
  assert.match(html, /<option value="or_coordinator">OR Coordinator<\/option>/);
  assert.match(html, /<option value="supervisor">Supervisor<\/option>/);
  assert.match(html, /<option value="auditor">Auditor<\/option>/);
  assert.match(html, /<button class="btn primary">Create account<\/button>/);
  assert.ok(!html.includes('data-error="email">'));
});

test('UI renderAccountsForm: field errors render in the matching field block', () => {
  const html = renderAccountsForm({ email: 'email already in use' });
  assert.match(html, /<p class="error" data-error="email">email already in use<\/p>/);
});

test('UI renderAccountsForm: general error (e.g. Forbidden) renders as a general error message', () => {
  const html = renderAccountsForm({ general: 'Forbidden' });
  assert.match(html, /<p class="error" data-error="general">Forbidden<\/p>/);
});

test('UI renderAccountsTable: empty state shows the exact empty-state message', () => {
  const html = renderAccountsTable([]);
  assert.match(html, /<p class="empty">No accounts yet beyond your own — create one above\.<\/p>/);
});

test('UI renderAccountsTable: non-empty list shows headers, active/inactive badges and formatted date, never raw id or ISO string', () => {
  const users = [
    { id: 'u1', email: 'active@example.com', role: 'technician', active: true, createdAt: '2026-01-01T00:00:00.000Z' },
    { id: 'u2', email: 'inactive@example.com', role: 'auditor', active: false, createdAt: '2026-01-02T00:00:00.000Z' },
  ];
  const html = renderAccountsTable(users);

  assert.match(html, /<table class="table">/);
  assert.match(html, />Email</);
  assert.match(html, />Role</);
  assert.match(html, />Active</);
  assert.match(html, />Created at</);

  assert.ok(html.includes('active@example.com'));
  assert.ok(html.includes('inactive@example.com'));
  assert.ok(html.includes('technician'));
  assert.ok(html.includes('auditor'));
  assert.match(html, /<span class="badge green">Active<\/span>/);
  assert.match(html, /<span class="badge red">Inactive<\/span>/);

  assert.ok(!html.includes('2026-01-01T00:00:00.000Z'));
  assert.ok(!html.includes('2026-01-02T00:00:00.000Z'));
  assert.ok(!html.includes('u1'));
  assert.ok(!html.includes('u2'));
});

test('UI feature module: exports expected metadata and does not touch the DOM at import time', () => {
  assert.equal(accountsCreateFeature.id, 'accounts-create');
  assert.equal(accountsCreateFeature.screen, 'accounts');
  assert.equal(accountsCreateFeature.order, 10);
  assert.equal(typeof accountsCreateFeature.mount, 'function');
});

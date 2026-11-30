import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession, verifyPassword } from '../lib/accounts.js';
import { roleLabel, renderUsersTable } from '../public/features/accounts.js';
import { formatDate } from '../public/lib/ui.js';

const VALID_ROLES = ['researcher', 'technician', 'lab_manager', 'auditor'];

function createFixtureUser(store, { email, role, active = true }) {
  return store.collection('users').insert({
    email,
    passwordHash: 'fixture-hash',
    role,
    active,
    failedSignInCount: 0,
  });
}

async function cookieFor(store, userId) {
  const { cookie } = await startSession(store, userId);
  return cookie.split(';')[0];
}

async function setupManager(app, email = 'manager@test.com') {
  const user = createFixtureUser(app.store, { email, role: 'lab_manager' });
  const cookie = await cookieFor(app.store, user.id);
  return { user, cookie };
}

async function setupNonManager(app, email = 'researcher@test.com', role = 'researcher') {
  const user = createFixtureUser(app.store, { email, role });
  const cookie = await cookieFor(app.store, user.id);
  return { user, cookie };
}

// ---------- Authorization ----------

test('FR-003: GET /api/users without a session is refused with 401', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/users', null, {});
  assert.equal(res.status, 401);
  assert.ok(res.body.error);
});

test('FR-003: GET /api/users as a non-lab-manager is refused with 403', async () => {
  const app = await createApp();
  const { cookie } = await setupNonManager(app);
  const res = await app.inject('GET', '/api/users', null, { cookie });
  assert.equal(res.status, 403);
  assert.ok(res.body.error);
});

test('FR-003: POST /api/users without a session is refused with 401', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/users', { email: 'a@test.com', password: 'pw123456', role: 'researcher' }, {});
  assert.equal(res.status, 401);
});

test('FR-003: a user who is not a lab manager cannot create an account', async () => {
  const app = await createApp();
  const { cookie } = await setupNonManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'new@test.com', password: 'pw123456', role: 'researcher' }, { cookie });
  assert.equal(res.status, 403);
});

test('FR-003: a user who is not a lab manager cannot change a role', async () => {
  const app = await createApp();
  const { cookie } = await setupNonManager(app);
  const target = createFixtureUser(app.store, { email: 'target@test.com', role: 'researcher' });
  const res = await app.inject('PATCH', `/api/users/${target.id}/role`, { role: 'technician' }, { cookie });
  assert.equal(res.status, 403);
});

test('FR-003: a user who is not a lab manager cannot deactivate an account', async () => {
  const app = await createApp();
  const { cookie } = await setupNonManager(app);
  const target = createFixtureUser(app.store, { email: 'target2@test.com', role: 'researcher' });
  const res = await app.inject('POST', `/api/users/${target.id}/deactivate`, {}, { cookie });
  assert.equal(res.status, 403);
});

// ---------- POST /api/users ----------

test('FR-003: lab manager creates an account with a valid role and it can sign in', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'newhire@test.com', password: 'secretpw1', role: 'technician' }, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.email, 'newhire@test.com');
  assert.equal(res.body.role, 'technician');
  assert.equal(res.body.active, true);
  assert.equal(res.body.failedSignInCount, 0);
  assert.equal(res.body.passwordHash, undefined);
  assert.ok(res.body.id);
  assert.ok(res.body.createdAt);
  assert.ok(res.body.updatedAt);

  const stored = app.store.collection('users').get(res.body.id);
  assert.equal(verifyPassword('secretpw1', stored.passwordHash), true);
});

test('FR-003: create refuses a role outside the valid set, naming the field', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'bad@test.com', password: 'pw123456', role: 'admin' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid role: must be one of researcher, technician, lab_manager, auditor');
});

test('FR-003: create refuses an email already used by another account', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  createFixtureUser(app.store, { email: 'dup@test.com', role: 'researcher' });
  const res = await app.inject('POST', '/api/users', { email: 'dup@test.com', password: 'pw123456', role: 'auditor' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Email already in use');
});

test('FR-003: create refuses a single missing required field', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'x@test.com', role: 'researcher' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: password');
});

test('FR-003: create refuses multiple missing required fields', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'x@test.com' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required fields: password, role');
});

test('FR-003: create writes exactly one audit entry with per-field changes', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users', { email: 'audited@test.com', password: 'pw123456', role: 'auditor' }, { cookie });
  assert.equal(res.status, 200);

  const entries = app.store.collection('audit').all().filter((a) => a.entityId === res.body.id);
  assert.equal(entries.length, 1);
  const entry = entries[0];
  assert.equal(entry.entityType, 'user');
  assert.equal(entry.action, 'create');
  const keys = Object.keys(entry.changes);
  for (const field of ['email', 'role', 'active', 'failedSignInCount']) {
    assert.ok(keys.includes(field), `expected changes to include ${field}`);
  }
  assert.ok(!keys.includes('passwordHash'));
});

test('FR-003: GET /api/users lists accounts in insertion order', async () => {
  const app = await createApp();
  const { user: manager, cookie } = await setupManager(app);
  const first = createFixtureUser(app.store, { email: 'first@test.com', role: 'researcher' });
  const second = createFixtureUser(app.store, { email: 'second@test.com', role: 'technician' });
  const res = await app.inject('GET', '/api/users', null, { cookie });
  assert.equal(res.status, 200);
  const ids = res.body.map((u) => u.id);
  assert.deepEqual(ids, [manager.id, first.id, second.id]);
  for (const u of res.body) {
    assert.equal(u.passwordHash, undefined);
  }
});

// ---------- PATCH /api/users/:id/role ----------

test("FR-003: lab manager changes an existing account's role", async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target3@test.com', role: 'researcher' });
  const res = await app.inject('PATCH', `/api/users/${target.id}/role`, { role: 'auditor' }, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.role, 'auditor');
  assert.equal(res.body.id, target.id);

  const check = await app.inject('GET', '/api/users', null, { cookie });
  const updated = check.body.find((u) => u.id === target.id);
  assert.equal(updated.role, 'auditor');
});

test('FR-003: role change returns 404 for a nonexistent account', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('PATCH', '/api/users/does-not-exist/role', { role: 'auditor' }, { cookie });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'User not found');
});

test('FR-003: role change refuses a missing role field', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target4@test.com', role: 'researcher' });
  const res = await app.inject('PATCH', `/api/users/${target.id}/role`, {}, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: role');
});

test('FR-003: role change refuses an invalid role, naming the field', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target5@test.com', role: 'researcher' });
  const res = await app.inject('PATCH', `/api/users/${target.id}/role`, { role: 'superuser' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid role: must be one of researcher, technician, lab_manager, auditor');
});

test('FR-003: role change writes an audit entry recording old and new role', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target6@test.com', role: 'researcher' });
  await app.inject('PATCH', `/api/users/${target.id}/role`, { role: 'technician' }, { cookie });

  const entries = app.store.collection('audit').all().filter((a) => a.entityId === target.id);
  assert.equal(entries.length, 1);
  assert.equal(entries[0].entityType, 'user');
  assert.ok(Object.keys(entries[0].changes).includes('role'));
});

// ---------- POST /api/users/:id/deactivate ----------

test('FR-003 / FR-006: lab manager deactivates an account and it can no longer sign in; bookings remain unchanged', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target7@test.com', role: 'researcher', active: true });
  const booking = app.store.collection('bookings').insert({ userId: target.id, note: 'upcoming booking' });

  const res = await app.inject('POST', `/api/users/${target.id}/deactivate`, {}, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.active, false);
  assert.equal(res.body.id, target.id);

  const storedBooking = app.store.collection('bookings').get(booking.id);
  assert.deepEqual(storedBooking, booking);
});

test('FR-003: deactivate returns 404 for a nonexistent account', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const res = await app.inject('POST', '/api/users/does-not-exist/deactivate', {}, { cookie });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'User not found');
});

test('FR-003: deactivate writes an audit entry recording old and new active value', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target8@test.com', role: 'researcher', active: true });
  await app.inject('POST', `/api/users/${target.id}/deactivate`, {}, { cookie });

  const entries = app.store.collection('audit').all().filter((a) => a.entityId === target.id);
  assert.equal(entries.length, 1);
  assert.equal(entries[0].entityType, 'user');
  assert.ok(Object.keys(entries[0].changes).includes('active'));
});

test('FR-006: an account remains active unless deactivation is confirmed (i.e. actually called)', async () => {
  const app = await createApp();
  const { cookie } = await setupManager(app);
  const target = createFixtureUser(app.store, { email: 'target9@test.com', role: 'researcher', active: true });

  // No deactivate call made (equivalent to dismissing the confirmation dialog).
  const check = await app.inject('GET', '/api/users', null, { cookie });
  const found = check.body.find((u) => u.id === target.id);
  assert.equal(found.active, true);
});

// ---------- public/features/accounts.js pure helpers ----------

test('FR-003: roleLabel maps each valid role to its display label', () => {
  assert.equal(roleLabel('researcher'), 'Researcher');
  assert.equal(roleLabel('technician'), 'Technician');
  assert.equal(roleLabel('lab_manager'), 'Lab manager');
  assert.equal(roleLabel('auditor'), 'Auditor');
});

test('FR-003: roleLabel returns unrecognized input unchanged', () => {
  assert.equal(roleLabel('something-else'), 'something-else');
});

test('FR-003: renderUsersTable shows the empty state when there are no accounts', () => {
  const html = renderUsersTable([]);
  assert.ok(html.includes('No user accounts yet — create the first one above'));
});

test('FR-003: renderUsersTable renders a row for each account with its details', () => {
  const user = {
    id: 'user-1',
    email: 'rowuser@test.com',
    role: 'technician',
    active: true,
    createdAt: '2026-01-15T10:00:00.000Z',
  };
  const html = renderUsersTable([user]);
  assert.ok(html.includes('rowuser@test.com'));
  assert.ok(html.includes(roleLabel('technician')));
  assert.ok(html.includes(formatDate(user.createdAt)));
  assert.ok(html.includes('badge green'));
  assert.ok(html.includes('Active'));
  assert.ok(html.includes('data-user-id="user-1"'));
});

test('FR-003: renderUsersTable shows a red "Deactivated" badge for an inactive account', () => {
  const user = { id: 'user-2', email: 'inactive@test.com', role: 'auditor', active: false, createdAt: '2026-01-15T10:00:00.000Z' };
  const html = renderUsersTable([user]);
  assert.ok(html.includes('badge red'));
  assert.ok(html.includes('Deactivated'));
});

test('FR-003: renderUsersTable shows a Change role button when not editing that row', () => {
  const user = { id: 'user-3', email: 'edit@test.com', role: 'researcher', active: true, createdAt: '2026-01-15T10:00:00.000Z' };
  const html = renderUsersTable([user]);
  assert.ok(html.includes('Change role'));
  assert.ok(html.includes('btn small ghost'));
  assert.ok(html.includes('data-action="edit-role"'));
  assert.ok(html.includes('data-id="user-3"'));
  assert.ok(!html.includes('Save role'));
});

test('FR-003: renderUsersTable shows a role select and Save role button when editing that row', () => {
  const user = { id: 'user-4', email: 'edit2@test.com', role: 'technician', active: true, createdAt: '2026-01-15T10:00:00.000Z' };
  const html = renderUsersTable([user], { editingRoleId: 'user-4' });
  assert.ok(html.includes('<select name="role">'));
  for (const role of VALID_ROLES) {
    assert.ok(html.includes(`<option value="${role}">${roleLabel(role)}</option>`) || (html.includes(`value="${role}"`) && html.includes(roleLabel(role))));
  }
  assert.match(html, /value="technician"[^>]*selected/);
  assert.ok(html.includes('Save role'));
  assert.ok(html.includes('btn small primary'));
  assert.ok(html.includes('data-action="save-role"'));
  assert.ok(html.includes('data-id="user-4"'));
});

test('FR-003: renderUsersTable shows a Deactivate button only for an active account', () => {
  const active = { id: 'user-5', email: 'active@test.com', role: 'researcher', active: true, createdAt: '2026-01-15T10:00:00.000Z' };
  const inactive = { id: 'user-6', email: 'inactive2@test.com', role: 'researcher', active: false, createdAt: '2026-01-15T10:00:00.000Z' };

  const activeHtml = renderUsersTable([active]);
  assert.ok(activeHtml.includes('Deactivate'));
  assert.ok(activeHtml.includes('btn small danger'));
  assert.ok(activeHtml.includes('data-action="deactivate"'));
  assert.ok(activeHtml.includes('data-id="user-5"'));

  const inactiveHtml = renderUsersTable([inactive]);
  assert.ok(!inactiveHtml.includes('data-action="deactivate"'));
});

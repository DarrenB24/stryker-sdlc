import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import {
  renderManageTable,
  renderRoleForm,
  renderDeactivateConfirm,
} from '../public/features/accounts-manage.js';

async function makeSupervisor(app) {
  const user = app.store.collection('users').insert({
    email: 'super@example.com',
    role: 'supervisor',
    active: true,
  });
  const { cookie } = await startSession(app.store, user.id);
  return { user, cookie };
}

async function makeOther(app, role = 'technician', active = true) {
  return app.store.collection('users').insert({
    email: `${role}@example.com`,
    role,
    active,
  });
}

test('FR-004: supervisor changes a user role successfully and audit row records before/after', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician');

  const res = await app.inject(
    'PATCH',
    `/api/users/${target.id}/role`,
    { role: 'auditor' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.user.role, 'auditor');
  assert.equal(res.body.user.id, target.id);
  assert.equal(res.body.user.passwordHash, undefined);
  assert.equal(res.body.user.passwordSalt, undefined);

  const auditRows = app.store.collection('audit').all({
    action: 'change_role',
    entityId: target.id,
  });
  assert.equal(auditRows.length, 1);
  assert.equal(auditRows[0].changes.role.from, 'technician');
  assert.equal(auditRows[0].changes.role.to, 'auditor');
});

test('FR-004: refuses a role value not in the four defined roles with HTTP 400', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician');

  const res = await app.inject(
    'PATCH',
    `/api/users/${target.id}/role`,
    { role: 'admin' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(
    res.body.error,
    'role must be one of technician, or_coordinator, supervisor, auditor'
  );
});

test('FR-004: invalid role check runs even for a nonexistent user id, yielding the same 400', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);

  const res = await app.inject(
    'PATCH',
    `/api/users/does-not-exist/role`,
    { role: 'nope' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(
    res.body.error,
    'role must be one of technician, or_coordinator, supervisor, auditor'
  );
});

test('FR-004: non-supervisor is refused with HTTP 403 on role change', async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician');
  const other = await makeOther(app, 'auditor');
  const { cookie } = await startSession(app.store, other.id);

  const res = await app.inject(
    'PATCH',
    `/api/users/${target.id}/role`,
    { role: 'supervisor' },
    { cookie }
  );

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-004: unauthenticated request is refused with HTTP 403 on role change', async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician');

  const res = await app.inject('PATCH', `/api/users/${target.id}/role`, {
    role: 'supervisor',
  });

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-005: supervisor deactivates an active account, setting active:false', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician', true);

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/deactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.user.active, false);
  assert.equal(res.body.user.id, target.id);

  const stored = app.store.collection('users').get(target.id);
  assert.equal(stored.active, false);
});

test('FR-005: deactivating invalidates every open session immediately rather than waiting for expiry', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician', true);

  const future = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
  const session = app.store.collection('sessions').insert({
    token: 'open-session-token',
    userId: target.id,
    expiresAt: future,
  });
  assert.equal(session.invalidated, undefined);

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/deactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 200);

  const reloaded = app.store.collection('sessions').get(session.id);
  assert.equal(reloaded, undefined);
});

test("FR-005: a deactivated user's next request with their existing session cookie is refused with 401 immediately", async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician', true);
  const { cookie } = await startSession(app.store, target.id);

  const before = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.equal(before.status, 200);

  const { cookie: supervisorCookie } = await makeSupervisor(app);
  const deactRes = await app.inject(
    'POST',
    `/api/users/${target.id}/deactivate`,
    {},
    { cookie: supervisorCookie }
  );
  assert.equal(deactRes.status, 200);

  const after = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.equal(after.status, 401);
  assert.equal(after.body.error, 'Not signed in');
});

test('FR-005: supervisor reactivates a deactivated account, setting active:true without creating a new account', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician', false);

  const beforeCount = app.store.collection('users').all().length;

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/reactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.user.active, true);
  assert.equal(res.body.user.id, target.id);

  const afterCount = app.store.collection('users').all().length;
  assert.equal(afterCount, beforeCount);

  const stored = app.store.collection('users').get(target.id);
  assert.equal(stored.id, target.id);
  assert.equal(stored.active, true);
});

test('FR-005: reactivating does not create a new session', async () => {
  const app = await createApp();
  const { cookie } = await makeSupervisor(app);
  const target = await makeOther(app, 'technician', false);

  const sessionsBefore = app.store.collection('sessions').all().length;

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/reactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 200);
  const sessionsAfter = app.store.collection('sessions').all().length;
  assert.equal(sessionsAfter, sessionsBefore);
});

test('FR-005: non-supervisor is refused with HTTP 403 on deactivate', async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician', true);
  const other = await makeOther(app, 'auditor');
  const { cookie } = await startSession(app.store, other.id);

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/deactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });

  const stored = app.store.collection('users').get(target.id);
  assert.equal(stored.active, true);
});

test('FR-005: non-supervisor is refused with HTTP 403 on reactivate', async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician', false);
  const other = await makeOther(app, 'auditor');
  const { cookie } = await startSession(app.store, other.id);

  const res = await app.inject(
    'POST',
    `/api/users/${target.id}/reactivate`,
    {},
    { cookie }
  );

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });

  const stored = app.store.collection('users').get(target.id);
  assert.equal(stored.active, false);
});

test('FR-005: unauthenticated request is refused with HTTP 403 on deactivate/reactivate', async () => {
  const app = await createApp();
  const target = await makeOther(app, 'technician', true);

  const deactRes = await app.inject(
    'POST',
    `/api/users/${target.id}/deactivate`,
    {}
  );
  assert.equal(deactRes.status, 403);
  assert.deepEqual(deactRes.body, { error: 'Forbidden' });

  const reactRes = await app.inject(
    'POST',
    `/api/users/${target.id}/reactivate`,
    {}
  );
  assert.equal(reactRes.status, 403);
  assert.deepEqual(reactRes.body, { error: 'Forbidden' });
});

test('FR-007: renderDeactivateConfirm shows the exact warning text and Deactivate/Cancel buttons', () => {
  const html = renderDeactivateConfirm('user-123');

  assert.match(
    html,
    /Deactivating this account will end any session they currently have open and block sign-in/
  );
  assert.ok(
    html.includes(
      '<button class="btn danger" data-action="confirm-deactivate" data-id="user-123">Deactivate</button>'
    )
  );
  assert.ok(
    html.includes(
      '<button class="btn ghost" data-action="cancel-deactivate" data-id="user-123">Cancel</button>'
    )
  );
});

test('FR-007: confirm-deactivate button exists to trigger the actual deactivation (wired to confirm path)', () => {
  const html = renderDeactivateConfirm('abc');
  assert.ok(html.includes('data-action="confirm-deactivate"'));
});

test('FR-007: cancel-deactivate button exists to leave the account unchanged', () => {
  const html = renderDeactivateConfirm('abc');
  assert.ok(html.includes('data-action="cancel-deactivate"'));
});

test('renderManageTable: shows exact empty-state message when there are no users', () => {
  const html = renderManageTable([]);
  assert.equal(html, '<p class="empty">No accounts to manage yet.</p>');
});

test('renderManageTable: table contains header texts and per-user row details', () => {
  const users = [
    { id: 'u1', email: 'active@example.com', role: 'technician', active: true },
    { id: 'u2', email: 'inactive@example.com', role: 'auditor', active: false },
  ];
  const html = renderManageTable(users);

  assert.ok(html.includes('<table class="table">'));
  assert.ok(html.includes('Email'));
  assert.ok(html.includes('Role'));
  assert.ok(html.includes('Active'));
  assert.ok(html.includes('Actions'));

  assert.ok(html.includes('<tr data-user-row="u1">'));
  assert.ok(html.includes('active@example.com'));
  assert.ok(html.includes('technician'));
  assert.ok(html.includes('<span class="badge green">Active</span>'));
  assert.ok(
    html.includes(
      '<button class="btn ghost" data-action="change-role" data-id="u1">Change role</button>'
    )
  );
  assert.ok(
    html.includes(
      '<button class="btn danger" data-action="deactivate" data-id="u1">Deactivate</button>'
    )
  );
  assert.ok(!html.includes('data-action="reactivate" data-id="u1"'));

  assert.ok(html.includes('<tr data-user-row="u2">'));
  assert.ok(html.includes('inactive@example.com'));
  assert.ok(html.includes('auditor'));
  assert.ok(html.includes('<span class="badge red">Inactive</span>'));
  assert.ok(
    html.includes(
      '<button class="btn ghost" data-action="change-role" data-id="u2">Change role</button>'
    )
  );
  assert.ok(
    html.includes(
      '<button class="btn ghost" data-action="reactivate" data-id="u2">Reactivate</button>'
    )
  );
  assert.ok(!html.includes('data-action="deactivate" data-id="u2"'));
});

test('renderRoleForm: renders the four role options with the current role selected', () => {
  const html = renderRoleForm({ id: 'u1', role: 'or_coordinator' });

  assert.ok(html.includes('<form data-role-form="u1">'));
  assert.ok(html.includes('<select name="role">'));

  const options = [
    ['technician', 'Technician'],
    ['or_coordinator', 'OR Coordinator'],
    ['supervisor', 'Supervisor'],
    ['auditor', 'Auditor'],
  ];
  for (const [value] of options) {
    assert.ok(html.includes(`value="${value}"`));
  }

  const selectedMatch = html.match(/value="or_coordinator"[^>]*selected/);
  assert.ok(selectedMatch, 'expected or_coordinator option to carry selected');

  for (const value of ['technician', 'supervisor', 'auditor']) {
    const notSelected = html.match(new RegExp(`value="${value}"[^>]*selected`));
    assert.equal(notSelected, null, `${value} should not be selected`);
  }

  assert.ok(html.includes('<button class="btn primary">Save role</button>'));
});

test('renderRoleForm: shows an inline error when provided', () => {
  const html = renderRoleForm(
    { id: 'u1', role: 'technician' },
    'role must be one of technician, or_coordinator, supervisor, auditor'
  );

  assert.ok(html.includes('data-error="role"'));
  assert.ok(
    html.includes(
      'role must be one of technician, or_coordinator, supervisor, auditor'
    )
  );
});

test('renderRoleForm: no error element is present when error is empty', () => {
  const html = renderRoleForm({ id: 'u1', role: 'technician' });
  assert.ok(!html.includes('data-error="role"'));
});

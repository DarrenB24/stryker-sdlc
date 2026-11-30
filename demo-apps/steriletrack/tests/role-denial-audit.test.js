import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession, hashPassword } from '../lib/accounts.js';

let counter = 0;

async function signInAs(app, role) {
  counter += 1;
  const user = await app.store.collection('users').insert({
    email: `role-denial-${role}-${counter}@example.com`,
    passwordHash: await hashPassword('Password123!'),
    role,
  });
  const { token } = await startSession(app.store, user.id);
  return { user, cookie: `sid=${token}` };
}

test('FR-006: GET /api/users denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('GET', '/api/users', null, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
  const entries = app.store.collection('audit').all({ action: 'list_users_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'user');
});

test('FR-006: PATCH /api/users/:id/role denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('PATCH', '/api/users/user-target-role/role', { role: 'supervisor' }, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'change_role_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'user');
  assert.equal(entries[0].entityId, 'user-target-role');
});

test('FR-006: PATCH /api/users/:id/role denial by an unauthenticated request is audited with a null actor', async () => {
  const app = await createApp();
  const res = await app.inject('PATCH', '/api/users/user-target-role-anon/role', { role: 'supervisor' }, {});
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'change_role_denied', entityId: 'user-target-role-anon' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, null);
  assert.equal(entries[0].entityType, 'user');
});

test('FR-006: POST /api/users/:id/deactivate denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('POST', '/api/users/user-target-deact/deactivate', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'deactivate_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'user');
  assert.equal(entries[0].entityId, 'user-target-deact');
});

test('FR-006: POST /api/users/:id/reactivate denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('POST', '/api/users/user-target-react/reactivate', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'reactivate_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'user');
  assert.equal(entries[0].entityId, 'user-target-react');
});

test('FR-006: POST /api/cases denial by a non-or_coordinator is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('POST', '/api/cases', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'create_case_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'case');
  assert.equal(entries[0].entityId, null);
});

test('FR-006: PUT /api/cases/:id denial by a non-or_coordinator is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('PUT', '/api/cases/case-target-1', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'update_case_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'case');
  assert.equal(entries[0].entityId, 'case-target-1');
});

test('FR-006: GET /api/cases denial of an unauthenticated request is recorded in the audit trail', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/cases', null, {});
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'list_cases_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, null);
  assert.equal(entries[0].entityType, 'case');
  assert.equal(entries[0].entityId, null);
});

test('FR-006: POST /api/loads/:id/trays denial by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const sup = await signInAs(app, 'supervisor');
  const res = await app.inject('POST', '/api/loads/load-target-trays/trays', {}, { cookie: sup.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'add_tray_to_load_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, sup.user.id);
  assert.equal(entries[0].entityType, 'load');
  assert.equal(entries[0].entityId, 'load-target-trays');
});

test('FR-006: POST /api/loads denial by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const sup = await signInAs(app, 'supervisor');
  const res = await app.inject('POST', '/api/loads', {}, { cookie: sup.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'create_load_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, sup.user.id);
  assert.equal(entries[0].entityType, 'load');
  assert.equal(entries[0].entityId, null);
});

test('FR-006: POST /api/loads/:id/recall denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('POST', '/api/loads/load-target-recall/recall', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'recall_load_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'load');
  assert.equal(entries[0].entityId, 'load-target-recall');
});

test('FR-006: GET /api/loads/:id/recall denial by a role outside supervisor/auditor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('GET', '/api/loads/load-target-view-recall/recall', null, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'view_recall_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'load');
  assert.equal(entries[0].entityId, 'load-target-view-recall');
});

test('FR-006: POST /api/loads/:id/results denial by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const sup = await signInAs(app, 'supervisor');
  const res = await app.inject('POST', '/api/loads/load-target-results/results', {}, { cookie: sup.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'record_results_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, sup.user.id);
  assert.equal(entries[0].entityType, 'load');
  assert.equal(entries[0].entityId, 'load-target-results');
});

test('FR-006: POST /api/trays/:id/assembly denial by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const sup = await signInAs(app, 'supervisor');
  const res = await app.inject('POST', '/api/trays/tray-target-assembly/assembly', {}, { cookie: sup.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'assembly_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, sup.user.id);
  assert.equal(entries[0].entityType, 'tray');
  assert.equal(entries[0].entityId, 'tray-target-assembly');
});

test('FR-006: POST /api/trays/:id/decontaminate denial by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const sup = await signInAs(app, 'supervisor');
  const res = await app.inject('POST', '/api/trays/tray-target-decon/decontaminate', {}, { cookie: sup.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'decontaminate_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, sup.user.id);
  assert.equal(entries[0].entityType, 'tray');
  assert.equal(entries[0].entityId, 'tray-target-decon');
});

test('FR-006: POST /api/trays denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('POST', '/api/trays', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'create_tray_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'tray');
  assert.equal(entries[0].entityId, null);
});

test('FR-006: POST /api/trays denial of an unauthenticated request is audited with a null actor', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/trays', {}, {});
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'create_tray_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, null);
  assert.equal(entries[0].entityType, 'tray');
  assert.equal(entries[0].entityId, null);
});

test('FR-006: PUT /api/trays/:id denial by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const tech = await signInAs(app, 'technician');
  const res = await app.inject('PUT', '/api/trays/tray-target-edit', {}, { cookie: tech.cookie });
  assert.equal(res.status, 403);
  const entries = app.store.collection('audit').all({ action: 'edit_tray_denied' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, tech.user.id);
  assert.equal(entries[0].entityType, 'tray');
  assert.equal(entries[0].entityId, 'tray-target-edit');
});

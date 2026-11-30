import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function makeUser(store, role) {
  const user = store.collection('users').insert({
    email: `${role}.${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'not-a-real-hash',
    role,
  });
  const { token } = await startSession(store, user.id);
  return { user, cookie: `sid=${token}` };
}

async function getAuditRecords(app, cookie) {
  const res = await app.inject('GET', '/api/audit', undefined, { cookie });
  assert.equal(res.status, 200);
  return res.body.records;
}

test('FR-025: dashboard refusal by a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: tech, cookie: techCookie } = await makeUser(app.store, 'technician');

  const refusal = await app.inject('GET', '/api/dashboard', undefined, { cookie: techCookie });
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'dashboard' && r.entityId === null && r.userId === tech.id
  );
  assert.ok(found, 'expected an audit record for the denied dashboard view');
});

test('FR-025: dashboard refusal while unauthenticated is recorded with a null userId', async () => {
  const app = await createApp();

  const refusal = await app.inject('GET', '/api/dashboard');
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'dashboard' && r.entityId === null && r.userId === null
  );
  assert.ok(found, 'expected an audit record for the denied dashboard view with null userId');
});

test('FR-025: issuing a tray refusal by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: supervisor, cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const caseId = 'case-fr025-issue';

  const refusal = await app.inject('POST', `/api/cases/${caseId}/issue`, {}, { cookie: supervisorCookie });
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'case' && r.entityId === caseId && r.userId === supervisor.id
  );
  assert.ok(found, 'expected an audit record for the denied tray issuance');
});

test('FR-025: returning a tray refusal by a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: supervisor, cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const trayId = 'tray-fr025-return';

  const refusal = await app.inject('POST', `/api/trays/${trayId}/return`, {}, { cookie: supervisorCookie });
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'tray' && r.entityId === trayId && r.userId === supervisor.id
  );
  assert.ok(found, 'expected an audit record for the denied tray return');
});

test('FR-025: listing case issuances while unauthenticated is recorded in the audit trail', async () => {
  const app = await createApp();
  const caseId = 'case-fr025-issuances';

  const refusal = await app.inject('GET', `/api/cases/${caseId}/issuances`);
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'case' && r.entityId === caseId && r.userId === null
  );
  assert.ok(found, 'expected an audit record for the denied issuances listing');
});

test('FR-025: audit log access refusal by an unauthorized role is recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: tech, cookie: techCookie } = await makeUser(app.store, 'technician');

  const refusal = await app.inject('GET', '/api/audit', undefined, { cookie: techCookie });
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'audit' && r.entityId === null && r.userId === tech.id
  );
  assert.ok(found, 'expected an audit record for the denied audit log view');
});

test('FR-025: audit log access refusal while unauthenticated is recorded with a null userId', async () => {
  const app = await createApp();

  const refusal = await app.inject('GET', '/api/audit');
  assert.equal(refusal.status, 403);
  assert.equal(refusal.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await makeUser(app.store, 'supervisor');
  const records = await getAuditRecords(app, supervisorCookie);
  const found = records.find(
    (r) => r.entityType === 'audit' && r.entityId === null && r.userId === null
  );
  assert.ok(found, 'expected an audit record for the denied audit log view with null userId');
});

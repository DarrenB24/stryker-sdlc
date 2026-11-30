import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession, audit } from '../lib/accounts.js';

function makeUser(store, role) {
  return store.collection('users').insert({
    email: `${role}.${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: hashPassword('whatever12345'),
  });
}

async function cookieFor(store, role) {
  const user = makeUser(store, role);
  const { cookie } = await startSession(store, user.id);
  return { user, cookie };
}

function qs(params) {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

async function seedAuditAt(store, params, at) {
  await audit(store, params);
  const all = store.collection('audit').all();
  const rec = all[all.length - 1];
  store.collection('audit').update(rec.id, { at });
  return rec;
}

// --- FR-026: authorization ---

test('FR-026 refuses an unauthenticated request with 403 Forbidden', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/audit');
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-026 refuses a technician with 403 Forbidden', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'technician');
  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-026 refuses an or_coordinator with 403 Forbidden', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'or_coordinator');
  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-026 allows a supervisor to read the audit trail (200)', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');
  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.records));
});

test('FR-026 allows an auditor to read the audit trail (200)', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'auditor');
  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.records));
});

// --- FR-026: filtering ---

test('FR-026 with no filters returns every audit record', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'edit', before: { status: 'dirty' }, after: { status: 'clean' } }, '2026-03-01T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'case', entityId: 'case-1', action: 'edit', before: { caseNumber: 'C-0001' }, after: { caseNumber: 'C-0002' } }, '2026-01-15T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'user', entityId: 'user-1', action: 'role-change', before: { role: 'technician' }, after: { role: 'supervisor' } }, '2026-04-01T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 5);
});

test('FR-026 filters by trayId to only records whose entityId matches', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'edit', before: { status: 'dirty' }, after: { status: 'clean' } }, '2026-03-01T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ trayId: 'tray-1' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 2);
  for (const rec of res.body.records) {
    assert.equal(rec.entityId, 'tray-1');
  }
});

test('FR-026 filters by loadId to only records whose entityId matches', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ loadId: 'load-1' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  assert.equal(res.body.records[0].entityId, 'load-1');
  assert.equal(res.body.records[0].entityType, 'load');
});

test('FR-026 filters by startDate to only records on or after that date', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'edit', before: { status: 'dirty' }, after: { status: 'clean' } }, '2026-03-01T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'user', entityId: 'user-1', action: 'role-change', before: { role: 'technician' }, after: { role: 'supervisor' } }, '2026-04-01T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ startDate: '2026-02-01' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 3);
  for (const rec of res.body.records) {
    assert.ok(rec.timestamp.slice(0, 10) >= '2026-02-01');
  }
});

test('FR-026 filters by endDate to only records on or before that date', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'case', entityId: 'case-1', action: 'edit', before: { caseNumber: 'C-0001' }, after: { caseNumber: 'C-0002' } }, '2026-01-15T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ endDate: '2026-02-01' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 2);
  for (const rec of res.body.records) {
    assert.ok(rec.timestamp.slice(0, 10) <= '2026-02-01');
  }
});

test('FR-026 combines startDate and endDate into an inclusive range', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'case', entityId: 'case-1', action: 'edit', before: { caseNumber: 'C-0001' }, after: { caseNumber: 'C-0002' } }, '2026-01-15T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'load', entityId: 'load-1', action: 'release', before: { status: 'open' }, after: { status: 'released' } }, '2026-02-10T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'edit', before: { status: 'dirty' }, after: { status: 'clean' } }, '2026-03-01T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ startDate: '2026-01-10', endDate: '2026-02-15' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 2);
  for (const rec of res.body.records) {
    assert.ok(rec.timestamp.slice(0, 10) >= '2026-01-10');
    assert.ok(rec.timestamp.slice(0, 10) <= '2026-02-15');
  }
});

test('FR-026 ANDs trayId together with a date range', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'create', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');
  await seedAuditAt(app.store, { actorId: 'u1', entityType: 'tray', entityId: 'tray-1', action: 'edit', before: { status: 'dirty' }, after: { status: 'clean' } }, '2026-03-01T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit' + qs({ trayId: 'tray-1', startDate: '2026-02-01' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  assert.equal(res.body.records[0].entityId, 'tray-1');
  assert.ok(res.body.records[0].timestamp.slice(0, 10) >= '2026-02-01');
});

test('FR-026 rejects an endDate before startDate with 400', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  const res = await app.inject('GET', '/api/audit' + qs({ startDate: '2026-05-01', endDate: '2026-04-01' }), null, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'End date must be on or after the start date');
});

test('FR-026 returned records expose exactly id, timestamp, userId, entityType, entityId, fields with fieldName/oldValue/newValue entries', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  await seedAuditAt(app.store, { actorId: 'actor-1', entityType: 'tray', entityId: 'tray-9', action: 'edit', before: { status: 'clean' }, after: { status: 'dirty' } }, '2026-01-05T08:00:00.000Z');

  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  const rec = res.body.records[0];
  assert.deepEqual(Object.keys(rec).sort(), ['entityId', 'entityType', 'fields', 'id', 'timestamp', 'userId'].sort());
  assert.ok(Array.isArray(rec.fields));
  assert.ok(rec.fields.length >= 1);
  for (const f of rec.fields) {
    assert.deepEqual(Object.keys(f).sort(), ['fieldName', 'newValue', 'oldValue'].sort());
  }
});

// --- FR-025: audit records created by other actions are surfaced correctly ---

test('FR-025 a tray audit record is surfaced with the acting user, timestamp and changed fields', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'auditor');

  const actor = makeUser(app.store, 'technician');
  await audit(app.store, { actorId: actor.id, entityType: 'tray', entityId: 'tray-42', action: 'create', before: null, after: { status: 'clean' } });

  const res = await app.inject('GET', '/api/audit' + qs({ trayId: 'tray-42' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  const rec = res.body.records[0];
  assert.equal(rec.entityType, 'tray');
  assert.equal(rec.entityId, 'tray-42');
  assert.equal(rec.userId, actor.id);
  assert.ok(typeof rec.timestamp === 'string' && rec.timestamp.length > 0);
  assert.ok(Array.isArray(rec.fields));
});

test('FR-025 a case audit record reflects the old and new value of an edited field (e.g. caseNumber)', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  const actor = makeUser(app.store, 'or_coordinator');
  await audit(app.store, { actorId: actor.id, entityType: 'case', entityId: 'case-7', action: 'edit', before: { caseNumber: 'C-0001' }, after: { caseNumber: 'C-0002' } });

  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  const rec = res.body.records.find((r) => r.entityType === 'case' && r.entityId === 'case-7');
  assert.ok(rec);
  const changed = rec.fields.find((f) => f.fieldName === 'caseNumber');
  assert.ok(changed);
  assert.equal(changed.oldValue, 'C-0001');
  assert.equal(changed.newValue, 'C-0002');
});

test('FR-025 a load audit record (physical parameters / indicator result) is surfaced when filtered by loadId', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'auditor');

  const actor = makeUser(app.store, 'technician');
  await audit(app.store, { actorId: actor.id, entityType: 'load', entityId: 'load-55', action: 'record-result', before: { biologicalIndicatorResult: null }, after: { biologicalIndicatorResult: 'pass' } });

  const res = await app.inject('GET', '/api/audit' + qs({ loadId: 'load-55' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  const rec = res.body.records[0];
  assert.equal(rec.entityType, 'load');
  assert.equal(rec.entityId, 'load-55');
  assert.equal(rec.userId, actor.id);
});

test('FR-025 an account role-change audit record is surfaced', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  const admin = makeUser(app.store, 'supervisor');
  const target = makeUser(app.store, 'technician');
  await audit(app.store, { actorId: admin.id, entityType: 'user', entityId: target.id, action: 'role-change', before: { role: 'technician' }, after: { role: 'or_coordinator' } });

  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  const rec = res.body.records.find((r) => r.entityType === 'user' && r.entityId === target.id);
  assert.ok(rec);
  const changed = rec.fields.find((f) => f.fieldName === 'role');
  assert.ok(changed);
  assert.equal(changed.oldValue, 'technician');
  assert.equal(changed.newValue, 'or_coordinator');
});

test('FR-025 a recall audit record is surfaced', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'auditor');

  const actor = makeUser(app.store, 'supervisor');
  await audit(app.store, { actorId: actor.id, entityType: 'recall', entityId: 'recall-3', action: 'create', before: null, after: { reason: 'failed indicator' } });

  const res = await app.inject('GET', '/api/audit', null, { cookie });
  assert.equal(res.status, 200);
  const rec = res.body.records.find((r) => r.entityType === 'recall' && r.entityId === 'recall-3');
  assert.ok(rec);
  assert.equal(rec.userId, actor.id);
});

test('FR-025 a role-refused (403) request is also recorded and surfaced in the audit trail', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'auditor');

  const actor = makeUser(app.store, 'technician');
  await audit(app.store, { actorId: actor.id, entityType: 'load', entityId: 'load-99', action: 'release-denied', before: {}, after: {} });

  const res = await app.inject('GET', '/api/audit' + qs({ loadId: 'load-99' }), null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.records.length, 1);
  const rec = res.body.records[0];
  assert.equal(rec.entityType, 'load');
  assert.equal(rec.entityId, 'load-99');
  assert.equal(rec.userId, actor.id);
  assert.ok(Array.isArray(rec.fields));
});

// --- FR-025: no endpoint edits or deletes audit records ---

test('FR-025 no route edits or deletes an audit record: write attempts do not succeed and the record is unchanged', async () => {
  const app = await createApp();
  const { cookie } = await cookieFor(app.store, 'supervisor');

  const actor = makeUser(app.store, 'technician');
  await audit(app.store, { actorId: actor.id, entityType: 'tray', entityId: 'tray-immutable', action: 'create', before: null, after: { status: 'clean' } });

  const before = await app.inject('GET', '/api/audit' + qs({ trayId: 'tray-immutable' }), null, { cookie });
  assert.equal(before.body.records.length, 1);
  const recordId = before.body.records[0].id;

  const putTop = await app.inject('PUT', '/api/audit', { foo: 'bar' }, { cookie });
  assert.ok(putTop.status >= 400);

  const putOne = await app.inject('PUT', `/api/audit/${recordId}`, { foo: 'bar' }, { cookie });
  assert.ok(putOne.status >= 400);

  const del = await app.inject('DELETE', `/api/audit/${recordId}`, null, { cookie });
  assert.ok(del.status >= 400);

  const after = await app.inject('GET', '/api/audit' + qs({ trayId: 'tray-immutable' }), null, { cookie });
  assert.equal(after.body.records.length, 1);
  assert.deepEqual(after.body.records[0], before.body.records[0]);
});

// --- FR-025: role-restriction refusals on previously un-audited routes are recorded end-to-end ---

test('FR-025 GET /api/dashboard refused for a non-supervisor is recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: technician, cookie: technicianCookie } = await cookieFor(app.store, 'technician');

  const res = await app.inject('GET', '/api/dashboard' + qs({ startDate: '2026-01-01', endDate: '2026-01-31' }), null, { cookie: technicianCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await cookieFor(app.store, 'supervisor');
  const auditRes = await app.inject('GET', '/api/audit', null, { cookie: supervisorCookie });
  assert.equal(auditRes.status, 200);
  const rec = auditRes.body.records.find((r) => r.entityType === 'dashboard' && r.userId === technician.id);
  assert.ok(rec, 'expected a dashboard-denied audit record for the denied technician');
});

test('FR-025 POST /api/cases/:id/issue refused for a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const coordinator = makeUser(app.store, 'or_coordinator');
  const theCase = app.store.collection('cases').insert({ caseNumber: 'C-9001', dateTime: '2026-01-01T08:00:00.000Z', operatingRoom: 'OR1', requestedBy: coordinator.id });

  const { user: or_coordinatorUser, cookie: deniedCookie } = await cookieFor(app.store, 'or_coordinator');

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: 'tray-x' }, { cookie: deniedCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await cookieFor(app.store, 'supervisor');
  const auditRes = await app.inject('GET', '/api/audit', null, { cookie: supervisorCookie });
  assert.equal(auditRes.status, 200);
  const rec = auditRes.body.records.find((r) => r.entityType === 'case' && r.entityId === theCase.id && r.userId === or_coordinatorUser.id);
  assert.ok(rec, 'expected an issue-denied audit record for the denied actor');
});

test('FR-025 POST /api/trays/:id/return refused for a non-technician is recorded in the audit trail', async () => {
  const app = await createApp();
  const tray = app.store.collection('trays').insert({ code: 'TR-09001', name: 'Tray', serviceLine: 'general', method: 'steam', wrapping: 'wrap', hasImplants: false, status: 'issued', currentLoadId: null, currentCaseId: null, sterileExpiryDate: null });

  const { user: deniedUser, cookie: deniedCookie } = await cookieFor(app.store, 'or_coordinator');

  const res = await app.inject('POST', `/api/trays/${tray.id}/return`, {}, { cookie: deniedCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const { cookie: auditorCookie } = await cookieFor(app.store, 'auditor');
  const auditRes = await app.inject('GET', '/api/audit', null, { cookie: auditorCookie });
  assert.equal(auditRes.status, 200);
  const rec = auditRes.body.records.find((r) => r.entityType === 'tray' && r.entityId === tray.id && r.userId === deniedUser.id);
  assert.ok(rec, 'expected a return-denied audit record for the denied actor');
});

test('FR-025 GET /api/cases/:id/issuances refused for an unauthenticated request is recorded in the audit trail', async () => {
  const app = await createApp();
  const coordinator = makeUser(app.store, 'or_coordinator');
  const theCase = app.store.collection('cases').insert({ caseNumber: 'C-9002', dateTime: '2026-01-01T08:00:00.000Z', operatingRoom: 'OR1', requestedBy: coordinator.id });

  const res = await app.inject('GET', `/api/cases/${theCase.id}/issuances`);
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await cookieFor(app.store, 'supervisor');
  const auditRes = await app.inject('GET', '/api/audit', null, { cookie: supervisorCookie });
  assert.equal(auditRes.status, 200);
  const rec = auditRes.body.records.find((r) => r.entityType === 'case' && r.entityId === theCase.id && r.userId === null);
  assert.ok(rec, 'expected a list-issuances-denied audit record for the unauthenticated request');
});

test('FR-025 GET /api/audit refused for an unauthorized role is itself recorded in the audit trail', async () => {
  const app = await createApp();
  const { user: deniedUser, cookie: deniedCookie } = await cookieFor(app.store, 'technician');

  const res = await app.inject('GET', '/api/audit', null, { cookie: deniedCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const { cookie: supervisorCookie } = await cookieFor(app.store, 'supervisor');
  const auditRes = await app.inject('GET', '/api/audit', null, { cookie: supervisorCookie });
  assert.equal(auditRes.status, 200);
  const rec = auditRes.body.records.find((r) => r.entityType === 'audit' && r.userId === deniedUser.id);
  assert.ok(rec, 'expected a view-audit-denied audit record for the denied technician');
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function signIn(store, { email, role }) {
  const user = store.collection('users').insert({
    email,
    role,
    passwordHash: hashPassword('whatever12345'),
  });
  const { cookie } = await startSession(store, user.id);
  return { user, headers: { cookie } };
}

test('FR-018: or_coordinator creates a case with trays and gets 201 with recorded tray requests', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord1@example.com', role: 'or_coordinator' });

  const res = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-001',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
    trayIds: ['tray-a', 'tray-b'],
  }, headers);

  assert.equal(res.status, 201);
  assert.equal(res.body.case.caseNumber, 'CASE-001');
  assert.deepEqual(res.body.requestedTrayIds, ['tray-a', 'tray-b']);
});

test('FR-018: create without caseNumber is refused with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord2@example.com', role: 'or_coordinator' });

  const res = await app.inject('POST', '/api/cases', {
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
  }, headers);

  assert.equal(res.status, 400);
  assert.match(res.body.error, /caseNumber/);
});

test('FR-018: create without dateTime is refused with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord3@example.com', role: 'or_coordinator' });

  const res = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-002',
    operatingRoom: 'OR-1',
  }, headers);

  assert.equal(res.status, 400);
  assert.match(res.body.error, /dateTime/);
});

test('FR-018: create without operatingRoom is refused with 400 naming the field', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord4@example.com', role: 'or_coordinator' });

  const res = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-003',
    dateTime: '2026-11-21T09:00',
  }, headers);

  assert.equal(res.status, 400);
  assert.match(res.body.error, /operatingRoom/);
});

test('FR-018: duplicate caseNumber is refused with 400', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord5@example.com', role: 'or_coordinator' });

  const first = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-DUP',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
  }, headers);
  assert.equal(first.status, 201);

  const second = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-DUP',
    dateTime: '2026-11-22T09:00',
    operatingRoom: 'OR-2',
  }, headers);

  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'case number already in use');
});

test('FR-018: non-or_coordinator is refused with 403 on create', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'tech1@example.com', role: 'technician' });

  const res = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-004',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
  }, headers);

  assert.equal(res.status, 403);
});

test('FR-018: non-or_coordinator is refused with 403 on edit', async () => {
  const app = await createApp();
  const { headers: coordHeaders } = await signIn(app.store, { email: 'coord6@example.com', role: 'or_coordinator' });
  const created = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-005',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
  }, coordHeaders);

  const { headers: techHeaders } = await signIn(app.store, { email: 'tech2@example.com', role: 'technician' });

  const res = await app.inject('PUT', '/api/cases/' + created.body.case.id, {
    caseNumber: 'CASE-005-X',
  }, techHeaders);

  assert.equal(res.status, 403);
});

test('FR-018: edit before any issuance is accepted and reflected in GET /api/cases', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord7@example.com', role: 'or_coordinator' });

  const created = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-006',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
    trayIds: ['tray-x'],
  }, headers);
  assert.equal(created.status, 201);
  const caseId = created.body.case.id;

  const edit = await app.inject('PUT', '/api/cases/' + caseId, {
    caseNumber: 'CASE-006-EDITED',
    dateTime: '2026-11-22T10:00',
    operatingRoom: 'OR-2',
    trayIds: ['tray-y', 'tray-z'],
  }, headers);

  assert.equal(edit.status, 200);
  assert.equal(edit.body.case.caseNumber, 'CASE-006-EDITED');
  assert.equal(edit.body.case.dateTime, '2026-11-22T10:00');
  assert.equal(edit.body.case.operatingRoom, 'OR-2');

  const list = await app.inject('GET', '/api/cases', undefined, headers);
  assert.equal(list.status, 200);
  const row = list.body.cases.find((c) => c.id === caseId);
  assert.ok(row);
  assert.equal(row.caseNumber, 'CASE-006-EDITED');
  assert.equal(row.operatingRoom, 'OR-2');
  assert.equal(row.requestedTrayCount, 2);
  assert.equal(row.locked, false);
});

test('FR-018: edit after an issuance exists for the case is refused with 400 naming the locked rule', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord8@example.com', role: 'or_coordinator' });

  const created = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-007',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
  }, headers);
  const caseId = created.body.case.id;

  app.store.collection('issuances').insert({ caseId });

  const edit = await app.inject('PUT', '/api/cases/' + caseId, {
    caseNumber: 'CASE-007-EDITED',
  }, headers);

  assert.equal(edit.status, 400);
  assert.equal(edit.body.error, 'this case is locked because a tray has already been issued to it');
});

test('FR-018: GET /api/cases reflects requestedTrayCount and locked correctly for locked vs unlocked cases', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, { email: 'coord9@example.com', role: 'or_coordinator' });

  const unlocked = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-008',
    dateTime: '2026-11-21T09:00',
    operatingRoom: 'OR-1',
    trayIds: ['tray-1', 'tray-2', 'tray-3'],
  }, headers);

  const locked = await app.inject('POST', '/api/cases', {
    caseNumber: 'CASE-009',
    dateTime: '2026-11-22T09:00',
    operatingRoom: 'OR-2',
    trayIds: ['tray-4'],
  }, headers);

  app.store.collection('issuances').insert({ caseId: locked.body.case.id });

  const list = await app.inject('GET', '/api/cases', undefined, headers);
  assert.equal(list.status, 200);

  const unlockedRow = list.body.cases.find((c) => c.id === unlocked.body.case.id);
  const lockedRow = list.body.cases.find((c) => c.id === locked.body.case.id);

  assert.equal(unlockedRow.requestedTrayCount, 3);
  assert.equal(unlockedRow.locked, false);

  assert.equal(lockedRow.requestedTrayCount, 1);
  assert.equal(lockedRow.locked, true);
});

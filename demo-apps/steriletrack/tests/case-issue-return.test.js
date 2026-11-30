import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function signIn(store, role, email) {
  const user = store.collection('users').insert({
    email,
    role,
    passwordHash: hashPassword('whatever12345'),
  });
  const { cookie } = await startSession(store, user.id);
  return { user, headers: { cookie } };
}

function makeCase(store, overrides = {}) {
  return store.collection('cases').insert({
    caseNumber: overrides.caseNumber ?? 'C-' + Math.floor(Math.random() * 100000),
    dateTime: overrides.dateTime ?? new Date().toISOString(),
    operatingRoom: overrides.operatingRoom ?? 'OR-1',
    requestedBy: overrides.requestedBy ?? 'some-user-id',
  });
}

function makeTray(store, overrides = {}) {
  return store.collection('trays').insert({
    code: overrides.code ?? 'TR-' + Math.floor(Math.random() * 100000),
    name: overrides.name ?? 'Test Tray',
    serviceLine: overrides.serviceLine ?? 'General',
    method: overrides.method ?? 'Steam',
    wrapping: overrides.wrapping ?? 'Wrap',
    status: overrides.status ?? 'sterile',
    currentCaseId: overrides.currentCaseId ?? null,
    sterileExpiryDate: overrides.sterileExpiryDate ?? null,
  });
}

test('FR-019: technician issues a Sterile, unexpired tray to a case -> 201 with tray/issuance linkage', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech1@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'sterile', sterileExpiryDate: null });

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 201);
  assert.equal(res.body.tray.status, 'issued');
  assert.equal(res.body.tray.currentCaseId, theCase.id);
  assert.equal(res.body.issuance.caseId, theCase.id);
  assert.equal(res.body.issuance.trayId, tray.id);
});

test('FR-019: issuing succeeds even when no caseRequestedTrays row exists for that tray (DEC-009, free choice)', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech2@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'sterile' });

  assert.equal(app.store.collection('caseRequestedTrays').all({ caseId: theCase.id }).length, 0);

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 201);
  assert.equal(res.body.tray.status, 'issued');
});

test('FR-019/FR-017: issuing a Sterile tray with a past sterileExpiryDate (Expired) -> 400 naming status', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech3@example.com');
  const theCase = makeCase(app.store);
  const pastDate = new Date(Date.now() - 1000 * 60 * 60).toISOString();
  const tray = makeTray(app.store, { status: 'sterile', sterileExpiryDate: pastDate });

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Sterile and unexpired to be issued');
});

test('FR-019: issuing a tray with a non-sterile status (e.g. decontamination) -> 400 naming required status', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech4@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'decontamination' });

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Sterile and unexpired to be issued');
});

test('FR-019: issuing a tray already issued (open issuance) to a second case -> 400 naming one-case-at-a-time rule', async () => {
  const app = await createApp();
  const { headers, user } = await signIn(app.store, 'technician', 'tech5@example.com');
  const otherCase = makeCase(app.store);
  const secondCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'sterile' });

  app.store.collection('issuances').insert({
    trayId: tray.id,
    caseId: otherCase.id,
    issuedBy: user.id,
    issuedAt: new Date().toISOString(),
    returnedBy: null,
    returnedAt: null,
  });

  const res = await app.inject('POST', `/api/cases/${secondCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already issued to another case');
});

test('FR-019: issuing a tray already issued to caseA (via real issue call) to caseB -> 400 naming one-case-at-a-time rule', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech5b@example.com');
  const caseA = makeCase(app.store);
  const caseB = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'sterile' });

  const issueRes = await app.inject('POST', `/api/cases/${caseA.id}/issue`, { trayId: tray.id }, headers);
  assert.equal(issueRes.status, 201);

  const res = await app.inject('POST', `/api/cases/${caseB.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already issued to another case');
});

test('FR-019: non-technician attempting to issue a tray -> 403', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'or_coordinator', 'coord1@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'sterile' });

  const res = await app.inject('POST', `/api/cases/${theCase.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 403);
});

test('FR-020: technician returns an Issued tray -> 200, tray becomes Decontamination, issuance closed', async () => {
  const app = await createApp();
  const { headers, user } = await signIn(app.store, 'technician', 'tech6@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'issued', currentCaseId: theCase.id });
  const issuance = app.store.collection('issuances').insert({
    caseId: theCase.id,
    trayId: tray.id,
    issuedBy: user.id,
    issuedAt: new Date().toISOString(),
    returnedBy: null,
    returnedAt: null,
  });

  const res = await app.inject('POST', `/api/trays/${tray.id}/return`, {}, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.status, 'decontamination');
  assert.equal(res.body.tray.currentCaseId, null);
  assert.ok(res.body.issuance.returnedAt);
  assert.equal(res.body.issuance.returnedBy, user.id);
  assert.equal(res.body.issuance.id, issuance.id);
});

test('FR-020: returning a tray that is not Issued (e.g. sterile) -> 400 naming required status', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'technician', 'tech7@example.com');
  const tray = makeTray(app.store, { status: 'sterile' });

  const res = await app.inject('POST', `/api/trays/${tray.id}/return`, {}, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Issued to be returned');
});

test('FR-020: non-technician attempting to return a tray -> 403', async () => {
  const app = await createApp();
  const { headers } = await signIn(app.store, 'or_coordinator', 'coord2@example.com');
  const theCase = makeCase(app.store);
  const tray = makeTray(app.store, { status: 'issued', currentCaseId: theCase.id });

  const res = await app.inject('POST', `/api/trays/${tray.id}/return`, {}, headers);

  assert.equal(res.status, 403);
});

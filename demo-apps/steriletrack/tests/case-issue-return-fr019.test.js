import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function createTechnicianHeaders(app) {
  const user = await app.store.collection('users').insert({
    email: 'fr019-technician@example.com',
    passwordHash: 'not-a-real-hash',
    role: 'technician',
  });
  const { cookie } = await startSession(app.store, user.id);
  return { cookie: cookie.split(';')[0] };
}

test('FR-019: refuses to issue a tray that already has an open issuance to another case, naming the one-case-at-a-time rule', async () => {
  const app = await createApp();
  const headers = await createTechnicianHeaders(app);

  const caseA = await app.store.collection('cases').insert({ caseNumber: 'FR019-A' });
  const caseB = await app.store.collection('cases').insert({ caseNumber: 'FR019-B' });
  const tray = await app.store.collection('trays').insert({ code: 'TR-FR019', status: 'sterile' });

  const first = await app.inject('POST', `/api/cases/${caseA.id}/issue`, { trayId: tray.id }, headers);
  assert.equal(first.status, 201);

  const second = await app.inject('POST', `/api/cases/${caseB.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'tray is already issued to another case');
});

test('FR-019: still refuses issuing a non-sterile tray with the sterile-status message when there is no open issuance', async () => {
  const app = await createApp();
  const headers = await createTechnicianHeaders(app);

  const caseA = await app.store.collection('cases').insert({ caseNumber: 'FR019-C' });
  const tray = await app.store.collection('trays').insert({ code: 'TR-FR019-2', status: 'dirty' });

  const res = await app.inject('POST', `/api/cases/${caseA.id}/issue`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Sterile and unexpired to be issued');
});

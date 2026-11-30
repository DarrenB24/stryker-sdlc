import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function technicianHeaders(app) {
  const user = app.store.collection('users').insert({
    email: 'technician-fr016@example.com',
    passwordHash: 'x',
    role: 'technician',
    name: 'FR-016 Technician',
  });
  const { token } = await startSession(app.store, user.id);
  return { cookie: `sid=${token}` };
}

test('FR-016: when a load fails on this call, every tray currently in it becomes needsReprocessing (camelCase) and can be sent to decontamination', async () => {
  const app = await createApp();
  const headers = await technicianHeaders(app);

  const load = app.store.collection('loads').insert({ status: 'open' });
  const tray = app.store.collection('trays').insert({
    status: 'inUse',
    currentLoadId: load.id,
  });

  const res = await app.inject(
    'POST',
    `/api/loads/${load.id}/results`,
    { physicalResult: 'fail' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.load.status, 'failed');

  const updatedTray = app.store.collection('trays').get(tray.id);
  assert.equal(updatedTray.status, 'needsReprocessing');

  const decontaminateRes = await app.inject(
    'POST',
    `/api/trays/${tray.id}/decontaminate`,
    {},
    headers
  );
  assert.equal(decontaminateRes.status, 200);
});

test('FR-016: a biological indicator result later recorded as fail for a load held pending it fails the load and sets its trays to needsReprocessing (camelCase)', async () => {
  const app = await createApp();
  const headers = await technicianHeaders(app);

  const load = app.store.collection('loads').insert({ status: 'open' });
  const tray = app.store.collection('trays').insert({
    status: 'inUse',
    currentLoadId: load.id,
  });

  const pendingRes = await app.inject(
    'POST',
    `/api/loads/${load.id}/results`,
    { physicalResult: 'pass', chemicalResult: 'pass', biResult: 'pending' },
    headers
  );
  assert.equal(pendingRes.status, 200);
  assert.equal(pendingRes.body.load.status, 'open');

  const failRes = await app.inject(
    'POST',
    `/api/loads/${load.id}/results`,
    { biResult: 'fail' },
    headers
  );

  assert.equal(failRes.status, 200);
  assert.equal(failRes.body.load.status, 'failed');

  const updatedTray = app.store.collection('trays').get(tray.id);
  assert.equal(updatedTray.status, 'needsReprocessing');

  const decontaminateRes = await app.inject(
    'POST',
    `/api/trays/${tray.id}/decontaminate`,
    {},
    headers
  );
  assert.equal(decontaminateRes.status, 200);

  const auditEntries = app.store
    .collection('audit')
    .all({ entityId: tray.id })
    .filter((entry) => entry.after && entry.after.status === 'needsReprocessing');
  assert.ok(auditEntries.length > 0);
});

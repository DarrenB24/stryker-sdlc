import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function createTechnicianSession(app, email) {
  const users = app.store.collection('users');
  const user = users.insert({
    email,
    passwordHash: await hashPassword('Password123!'),
    role: 'technician',
  });
  const { cookie } = startSession(app.store, user.id);
  return cookie;
}

test('FR-015: refuses adding a tray already in a different open load, naming the one-open-load rule', async () => {
  const app = await createApp();
  const cookie = await createTechnicianSession(app, 'tech-fr015-a@example.com');

  const loads = app.store.collection('loads');
  const trays = app.store.collection('trays');
  const loadTrays = app.store.collection('loadTrays');

  const loadA = loads.insert({ status: 'open', cycleType: 'steam' });
  const loadB = loads.insert({ status: 'open', cycleType: 'steam' });

  const tray = trays.insert({ status: 'in_load', method: 'steam' });
  loadTrays.insert({ loadId: loadA.id, trayId: tray.id });

  const res = await app.inject('POST', `/api/loads/${loadB.id}/trays`, { trayId: tray.id }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already in an open load');
});

test('FR-015: names the one-open-load rule before the tray-status rule, even when the tray\'s own status still reads Assembled', async () => {
  const app = await createApp();
  const cookie = await createTechnicianSession(app, 'tech-fr015-b@example.com');

  const loads = app.store.collection('loads');
  const trays = app.store.collection('trays');
  const loadTrays = app.store.collection('loadTrays');

  const loadA = loads.insert({ status: 'open', cycleType: 'steam' });
  const loadB = loads.insert({ status: 'open', cycleType: 'steam' });

  const tray = trays.insert({ status: 'assembled', method: 'steam' });
  loadTrays.insert({ loadId: loadA.id, trayId: tray.id });

  const res = await app.inject('POST', `/api/loads/${loadB.id}/trays`, { trayId: tray.id }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already in an open load');
});

test('FR-015: refuses re-adding a tray to the same open load it is already a member of', async () => {
  const app = await createApp();
  const cookie = await createTechnicianSession(app, 'tech-fr015-c@example.com');

  const loads = app.store.collection('loads');
  const trays = app.store.collection('trays');
  const loadTrays = app.store.collection('loadTrays');

  const loadA = loads.insert({ status: 'open', cycleType: 'steam' });
  const tray = trays.insert({ status: 'in_load', method: 'steam' });
  loadTrays.insert({ loadId: loadA.id, trayId: tray.id });

  const res = await app.inject('POST', `/api/loads/${loadA.id}/trays`, { trayId: tray.id }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already in an open load');
});

test('FR-015: does not refuse with the one-open-load message when the tray\'s prior load has been released (not open)', async () => {
  const app = await createApp();
  const cookie = await createTechnicianSession(app, 'tech-fr015-d@example.com');

  const loads = app.store.collection('loads');
  const trays = app.store.collection('trays');
  const loadTrays = app.store.collection('loadTrays');

  const releasedLoad = loads.insert({ status: 'released', cycleType: 'steam' });
  const loadB = loads.insert({ status: 'open', cycleType: 'steam' });

  const tray = trays.insert({ status: 'assembled', method: 'steam' });
  loadTrays.insert({ loadId: releasedLoad.id, trayId: tray.id });

  const res = await app.inject('POST', `/api/loads/${loadB.id}/trays`, { trayId: tray.id }, { cookie });

  assert.notEqual(res.body.error, 'tray is already in an open load');
});

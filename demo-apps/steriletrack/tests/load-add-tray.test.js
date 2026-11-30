import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { methodLabel, renderTrayList } from '../public/features/load-add-tray.js';

function makeUser(app, role, email) {
  return app.store.collection('users').insert({ email, role, passwordHash: 'x' });
}

function authHeaders(app, user) {
  const { token } = startSession(app.store, user.id);
  return { cookie: 'sid=' + token };
}

function makeLoad(app, overrides = {}) {
  return app.store.collection('loads').insert({
    number: overrides.number || 'L-' + Math.random().toString(36).slice(2),
    sterilizerId: overrides.sterilizerId || 'STER-1',
    cycleType: overrides.cycleType || 'steam',
    status: overrides.status || 'open',
    physicalResult: null,
    chemicalResult: null,
    biRequired: false,
    biResult: null,
    createdBy: overrides.createdBy || 'someone',
    releasedBy: null,
    releasedAt: null,
    failedAt: null,
  });
}

function makeTray(app, overrides = {}) {
  return app.store.collection('trays').insert({
    code: overrides.code || 'TR-' + Math.random().toString(36).slice(2, 7),
    name: overrides.name || 'Tray',
    serviceLine: overrides.serviceLine || 'ortho',
    method: overrides.method || 'steam',
    wrapping: overrides.wrapping || 'wrap',
    hasImplants: overrides.hasImplants || false,
    status: overrides.status || 'assembled',
    currentLoadId: null,
    currentCaseId: null,
    sterileExpiryDate: null,
  });
}

test('FR-015: technician adds an Assembled tray matching the cycle type to an open load', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech1@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.status, 'in_load');
  assert.equal(res.body.tray.currentLoadId, load.id);
  assert.equal(res.body.load.id, load.id);

  const rows = app.store.collection('loadTrays').all({ loadId: load.id });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].trayId, tray.id);
  assert.equal(typeof rows[0].addedAt, 'string');
});

test('FR-015: rejects adding a 13th tray to a load that already holds 12', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech2@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });

  for (let i = 0; i < 12; i++) {
    app.store.collection('loadTrays').insert({ loadId: load.id, trayId: 'filler-' + i, addedAt: new Date().toISOString() });
  }

  const tray = makeTray(app, { method: 'steam' });
  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'a load holds at most 12 trays');
});

test("FR-015: rejects a tray whose method does not match the load's cycle type", async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech3@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'low_temperature' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.match(res.body.error, /cycle type/);
});

test('FR-015: rejects a tray that is not Assembled', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech4@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam', status: 'cleaning' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Assembled to add it to a load');
});

test('FR-013: rejects a tray that is Needs repair when added to a sterilizer load', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech5@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam', status: 'needs_repair' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray must be Assembled to add it to a load');
});

test('FR-015: rejects a tray that is already in another open load', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech6@x.com');
  const headers = authHeaders(app, tech);
  const load1 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-A' });
  const load2 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-B' });
  const tray = makeTray(app, { method: 'steam' });

  app.store.collection('loadTrays').insert({ loadId: load1.id, trayId: tray.id, addedAt: new Date().toISOString() });

  const res = await app.inject('POST', `/api/loads/${load2.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already in an open load');
});

test('FR-015: rejects a tray already added to another open load via the API (not just a direct row)', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech6c@x.com');
  const headers = authHeaders(app, tech);
  const load1 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-E' });
  const load2 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-F' });
  const tray = makeTray(app, { method: 'steam' });

  const firstAdd = await app.inject('POST', `/api/loads/${load1.id}/trays`, { trayId: tray.id }, headers);
  assert.equal(firstAdd.status, 200);
  assert.equal(firstAdd.body.tray.status, 'in_load');

  const res = await app.inject('POST', `/api/loads/${load2.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'tray is already in an open load');
});

test('FR-015: allows adding a tray that was previously in a load that is no longer open', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech6b@x.com');
  const headers = authHeaders(app, tech);
  const load1 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-C', status: 'released' });
  const load2 = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, number: 'L-D' });
  const tray = makeTray(app, { method: 'steam' });

  app.store.collection('loadTrays').insert({ loadId: load1.id, trayId: tray.id, addedAt: new Date().toISOString() });

  const res = await app.inject('POST', `/api/loads/${load2.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 200);
});

test('FR-015: rejects a non-technician actor with 403', async () => {
  const app = await createApp();
  const other = makeUser(app, 'nurse', 'nurse1@x.com');
  const headers = authHeaders(app, other);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: other.id });
  const tray = makeTray(app, { method: 'steam' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-015: returns 404 when the load does not exist', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech7@x.com');
  const headers = authHeaders(app, tech);
  const tray = makeTray(app, { method: 'steam' });

  const res = await app.inject('POST', '/api/loads/does-not-exist/trays', { trayId: tray.id }, headers);

  assert.equal(res.status, 404);
});

test('FR-015: rejects adding a tray to a load that is not open', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech8@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id, status: 'released' });
  const tray = makeTray(app, { method: 'steam' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'load must be open to add trays');
});

test('FR-015: requires trayId in the request body', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech9@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, {}, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: trayId');
});

test('FR-015: returns 404 when the tray cannot be found by id or code', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech10@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: 'nonexistent' }, headers);

  assert.equal(res.status, 404);
});

test('FR-015: resolves a tray by its human-readable code', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech11@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam', code: 'TR-00099' });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: 'TR-00099' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.tray.id, tray.id);
});

test('FR-015: sets load.biRequired true when a steam load gains a tray with implants', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech12@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam', hasImplants: true });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.biRequired, true);
});

test('FR-015: does not set biRequired for a low_temperature load even with implants', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech13@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'low_temperature', createdBy: tech.id });
  const tray = makeTray(app, { method: 'low_temperature', hasImplants: true });

  const res = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.load.biRequired, false);
});

test('FR-015: GET /api/loads/:id/trays requires a signed-in session', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech14@x.com');
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });

  const res = await app.inject('GET', `/api/loads/${load.id}/trays`, undefined, {});

  assert.equal(res.status, 401);
});

test('FR-015: GET /api/loads/:id/trays returns 404 for an unknown load', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech15@x.com');
  const headers = authHeaders(app, tech);

  const res = await app.inject('GET', '/api/loads/does-not-exist/trays', undefined, headers);

  assert.equal(res.status, 404);
});

test('FR-015: GET /api/loads/:id/trays lists trays added to the load with addedAt', async () => {
  const app = await createApp();
  const tech = makeUser(app, 'technician', 'tech16@x.com');
  const headers = authHeaders(app, tech);
  const load = makeLoad(app, { cycleType: 'steam', createdBy: tech.id });
  const tray = makeTray(app, { method: 'steam', code: 'TR-00123', name: 'Tray X' });

  const addRes = await app.inject('POST', `/api/loads/${load.id}/trays`, { trayId: tray.id }, headers);
  assert.equal(addRes.status, 200);

  const res = await app.inject('GET', `/api/loads/${load.id}/trays`, undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 1);
  assert.equal(res.body.trays[0].code, 'TR-00123');
  assert.equal(res.body.trays[0].name, 'Tray X');
  assert.equal(typeof res.body.trays[0].addedAt, 'string');
});

test('FR-015: methodLabel maps steam and low_temperature to display labels', () => {
  assert.equal(methodLabel('steam'), 'Steam');
  assert.equal(methodLabel('low_temperature'), 'Low temperature');
  assert.equal(methodLabel('other'), 'other');
});

test('FR-015: renderTrayList shows an empty-state message when there are no trays', () => {
  const out = renderTrayList([]);
  assert.match(out, /No trays in this load yet\./);
});

test('FR-015: renderTrayList includes each tray\'s code, name and method label', () => {
  const trays = [
    { code: 'TR-00001', name: 'Tray One', method: 'steam' },
    { code: 'TR-00002', name: 'Tray Two', method: 'low_temperature' },
  ];
  const out = renderTrayList(trays);
  assert.match(out, /TR-00001/);
  assert.match(out, /Tray One/);
  assert.match(out, /Steam/);
  assert.match(out, /TR-00002/);
  assert.match(out, /Tray Two/);
  assert.match(out, /Low temperature/);
});

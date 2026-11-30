import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function createSession(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: hashPassword('x'),
  });
  const { cookie } = await startSession(app.store, user.id);
  return cookie;
}

test('FR-027 DELETE /api/trays/:id does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/trays/nonexistent-id');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

test('FR-027 DELETE /api/loads/:id does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/loads/nonexistent-id');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

test('FR-027 DELETE /api/loads/:id/results does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/loads/nonexistent-id/results');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

test('FR-027 DELETE /api/cases/:id does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/cases/nonexistent-id');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

test('FR-027 DELETE /api/loads/:id/recall does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/loads/nonexistent-id/recall');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

test('FR-027 DELETE /api/audit/:id does not delete and returns the router standard 404/405', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/audit/nonexistent-id');
  assert.ok(res.status === 404 || res.status === 405);
  assert.notEqual(res.status, 200);
  assert.notEqual(res.status, 204);
});

const RETENTION_PATHS = [
  '/api/trays/nonexistent-id',
  '/api/loads/nonexistent-id',
  '/api/loads/nonexistent-id/results',
  '/api/cases/nonexistent-id',
  '/api/loads/nonexistent-id/recall',
  '/api/audit/nonexistent-id',
];

for (const path of RETENTION_PATHS) {
  test(`NFR-005 DELETE ${path} is registered and refuses with 405 instead of deleting`, async () => {
    const app = await createApp();
    const res = await app.inject('DELETE', path);
    assert.equal(res.status, 405);
    assert.equal(res.body.error, 'Records are retained; deletion is not supported.');
  });

  test(`NFR-005 DELETE ${path} refuses the same way even with a signed-in session`, async () => {
    const app = await createApp();
    const cookie = await createSession(app, 'supervisor');
    const res = await app.inject('DELETE', path, undefined, { cookie });
    assert.equal(res.status, 405);
    assert.equal(res.body.error, 'Records are retained; deletion is not supported.');
  });
}

test('NFR-005 an unregistered DELETE path still falls through to the router\'s generic 404', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/unknown/x');
  assert.equal(res.status, 404);
  assert.notEqual(res.body.error, 'Records are retained; deletion is not supported.');
});

test('FR-027 a tray created today remains retrievable via GET /api/trays', async () => {
  const app = await createApp();
  const cookie = await createSession(app, 'supervisor');

  const createRes = await app.inject('POST', '/api/trays', {
    code: 'TR-00001',
    name: 'Basic Pack',
    serviceLine: 'Ortho',
    method: 'steam',
    wrapping: 'wrap',
    hasImplants: false,
    instruments: [{ name: 'Scissors', expectedCount: 2 }],
  }, { cookie });
  assert.equal(createRes.status, 201);
  const trayId = createRes.body.tray.id;

  const listRes = await app.inject('GET', '/api/trays', undefined, { cookie });
  assert.ok(listRes.body.trays.some((t) => t.id === trayId));
});

test('FR-027 a load created today remains retrievable via GET /api/loads', async () => {
  const app = await createApp();
  const cookie = await createSession(app, 'technician');

  const createRes = await app.inject('POST', '/api/loads', {
    number: 'L-0001',
    sterilizerId: 'STR-1',
    cycleType: 'steam',
  }, { cookie });
  assert.equal(createRes.status, 201);
  const loadId = createRes.body.load.id;

  const listRes = await app.inject('GET', '/api/loads', undefined, { cookie });
  assert.ok(listRes.body.loads.some((l) => l.id === loadId));
});

test('FR-027 a case created today remains retrievable via GET /api/cases', async () => {
  const app = await createApp();
  const cookie = await createSession(app, 'or_coordinator');

  const createRes = await app.inject('POST', '/api/cases', {
    caseNumber: 'C-0001',
    dateTime: new Date().toISOString(),
    operatingRoom: 'OR-1',
  }, { cookie });
  assert.equal(createRes.status, 201);
  const caseId = createRes.body.case.id;

  const listRes = await app.inject('GET', '/api/cases', undefined, { cookie });
  assert.ok(listRes.body.cases.some((c) => c.id === caseId));
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signInAsResearcher(app) {
  const researcher = await app.store.collection('users').insert({
    email: 'researcher@example.com',
    passwordHash: 'not-a-real-hash',
    role: 'researcher',
    name: 'Researcher One',
  });
  const { cookie } = await startSession(app.store, researcher.id);
  return { researcher, cookie };
}

test('FR-005 a non-lab_manager calling POST /api/equipment gets 403 and an audit record of the attempt', async () => {
  const app = await createApp();
  const { researcher, cookie } = await signInAsResearcher(app);

  const res = await app.inject('POST', '/api/equipment', {
    assetTag: 'EQ-200',
    name: 'Oscilloscope',
    category: 'Electronics',
    location: 'Lab A',
    calibrationIntervalDays: 90,
    lastCalibrationDate: '2026-01-01',
  }, { cookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const records = await app.store.collection('audit').all({
    action: 'access-denied',
    entityType: 'user',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) => r.changes && r.changes.path && r.changes.path.to === '/api/equipment'
      && r.changes.method && r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an access-denied audit record for POST /api/equipment');
});

test('FR-005 a non-lab_manager calling POST /api/equipment/:id/retire gets 403 and an audit record of the attempt', async () => {
  const app = await createApp();
  const { researcher, cookie } = await signInAsResearcher(app);

  const item = await app.store.collection('equipment').insert({
    assetTag: 'EQ-100',
    status: 'available',
  });

  const res = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, { cookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');

  const records = await app.store.collection('audit').all({
    action: 'access-denied',
    entityType: 'user',
    entityId: researcher.id,
  });

  assert.ok(records.length >= 1);
  const match = records.find(
    (r) => r.changes && r.changes.path && r.changes.path.to === `/api/equipment/${item.id}/retire`
      && r.changes.method && r.changes.method.to === 'POST'
  );
  assert.ok(match, 'expected an access-denied audit record for POST /api/equipment/:id/retire');
});

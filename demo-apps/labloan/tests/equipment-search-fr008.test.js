import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signedInHeaders(app, overrides = {}) {
  const user = app.store.collection('users').insert({
    email: `viewer-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role: 'staff',
    ...overrides,
  });
  const session = await startSession(app.store, user.id);
  return { cookie: session.cookie.split(';')[0].trim() };
}

async function managerHeaders(app) {
  const manager = app.store.collection('users').insert({
    email: `manager-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role: 'lab_manager',
  });
  const session = await startSession(app.store, manager.id);
  return { cookie: session.cookie.split(';')[0].trim() };
}

test('FR-008 excludes items retired via POST /api/equipment/:id/retire (lowercase status) by default', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const mgrHeaders = await managerHeaders(app);
  const item = app.store.collection('equipment').insert({ assetTag: 'TR-00077', status: 'Available' });

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, mgrHeaders);
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const res = await app.inject('GET', '/api/equipment', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.some((i) => i.id === item.id), false);
});

test('FR-008 includes retired items (lowercase status) when includeRetired=true', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const mgrHeaders = await managerHeaders(app);
  const item = app.store.collection('equipment').insert({ assetTag: 'TR-00078', status: 'Available' });

  const retireRes = await app.inject('POST', `/api/equipment/${item.id}/retire`, {}, mgrHeaders);
  assert.equal(retireRes.status, 200);
  assert.equal(retireRes.body.status, 'retired');

  const res = await app.inject('GET', '/api/equipment?includeRetired=true', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.some((i) => i.id === item.id), true);
});

test('FR-008 excludes legacy items with status "Retired" (capitalized) by default', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const item = app.store.collection('equipment').insert({ assetTag: 'TR-00079', status: 'Retired' });

  const res = await app.inject('GET', '/api/equipment', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.some((i) => i.id === item.id), false);
});

test('FR-008 includes legacy items with status "Retired" (capitalized) when includeRetired=true', async () => {
  const app = await createApp();
  const headers = await signedInHeaders(app);
  const item = app.store.collection('equipment').insert({ assetTag: 'TR-00080', status: 'Retired' });

  const res = await app.inject('GET', '/api/equipment?includeRetired=true', undefined, headers);
  assert.equal(res.status, 200);
  assert.equal(res.body.some((i) => i.id === item.id), true);
});

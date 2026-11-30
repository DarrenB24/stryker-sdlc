import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signInAs(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@test.com`,
    role,
    passwordHash: '',
  });
  const { cookie } = startSession(app.store, user.id);
  return cookie;
}

const day = 86400000;

function isoOffsetDays(offset) {
  return new Date(Date.now() + offset * day).toISOString();
}

function dateOffsetDays(offset) {
  return isoOffsetDays(offset).slice(0, 10);
}

test('FR-024 refuses a non-supervisor with 403 {error: Forbidden}', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'technician');
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-01-01&endDate=2026-01-31',
    {},
    { cookie },
  );
  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-024 refuses a request with no session with 403 {error: Forbidden}', async () => {
  const app = await createApp();
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-01-01&endDate=2026-01-31',
    {},
    {},
  );
  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Forbidden' });
});

test('FR-024 rejects a missing startDate query param with 400 Missing required field: startDate', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const res = await app.inject(
    'GET',
    '/api/dashboard?endDate=2026-01-31',
    {},
    { cookie },
  );
  assert.equal(res.status, 400);
  assert.deepEqual(res.body, { error: 'Missing required field: startDate' });
});

test('FR-024 rejects missing startDate and endDate with 400 Missing required fields: startDate, endDate', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const res = await app.inject('GET', '/api/dashboard', {}, { cookie });
  assert.equal(res.status, 400);
  assert.deepEqual(res.body, {
    error: 'Missing required fields: startDate, endDate',
  });
});

test('FR-024 rejects an end date before the start date with 400 end date must be on or after the start date', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-02-10&endDate=2026-02-01',
    {},
    { cookie },
  );
  assert.equal(res.status, 400);
  assert.deepEqual(res.body, {
    error: 'end date must be on or after the start date',
  });
});

test('FR-024 computes loadsRun and failedPercentage for 4 in-range loads with 1 failed as 25%', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const loads = app.store.collection('loads');

  loads.insert({
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: 'pass',
    releasedAt: '2026-01-05T10:00:00.000Z',
  });
  loads.insert({
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: 'pass',
    releasedAt: '2026-01-10T10:00:00.000Z',
  });
  loads.insert({
    status: 'failed',
    physicalResult: 'fail',
    chemicalResult: null,
    failedAt: '2026-01-15T10:00:00.000Z',
  });
  loads.insert({
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: 'pass',
    releasedAt: '2026-01-20T10:00:00.000Z',
  });
  // Out of range: should not be counted
  loads.insert({
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: 'pass',
    releasedAt: '2026-02-05T10:00:00.000Z',
  });
  // In range but no results recorded: should not be counted
  loads.insert({
    status: 'open',
    physicalResult: null,
    chemicalResult: null,
    releasedAt: '2026-01-12T10:00:00.000Z',
  });

  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-01-01&endDate=2026-01-31',
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.loadsRun, 4);
  assert.equal(res.body.failedPercentage, 25);
});

test('FR-024 uses the results-recorded (updatedAt) timestamp when releasedAt and failedAt are absent', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const loads = app.store.collection('loads');

  loads.insert({
    status: 'released',
    physicalResult: 'pass',
    chemicalResult: 'pass',
  });

  const today = dateOffsetDays(0);
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${today}&endDate=${today}`,
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.loadsRun, 1);
});

test('FR-024 returns 0 loads run and 0 percent failed for a range with no loads, not an error', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2020-01-01&endDate=2020-01-02',
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.loadsRun, 0);
  assert.equal(res.body.failedPercentage, 0);
  assert.equal(res.body.traysReprocessed, 0);
});

test('FR-024 counts traysReprocessed from audit status transitions to needs_reprocessing within the range, including repeats, excluding other entity types and statuses', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const audit = app.store.collection('audit');

  audit.insert({
    entityType: 'tray',
    entityId: 'tray-1',
    action: 'update',
    changes: { status: { from: 'in_load', to: 'needs_reprocessing' } },
    at: '2026-02-05T00:00:00.000Z',
  });
  // Same tray transitioning twice in range: counted twice, not deduplicated
  audit.insert({
    entityType: 'tray',
    entityId: 'tray-1',
    action: 'update',
    changes: { status: { from: 'sterile', to: 'needs_reprocessing' } },
    at: '2026-02-10T00:00:00.000Z',
  });
  // Out of range
  audit.insert({
    entityType: 'tray',
    entityId: 'tray-2',
    action: 'update',
    changes: { status: { from: 'in_load', to: 'needs_reprocessing' } },
    at: '2026-03-01T00:00:00.000Z',
  });
  // Wrong entity type
  audit.insert({
    entityType: 'load',
    entityId: 'load-1',
    action: 'update',
    changes: { status: { from: 'open', to: 'needs_reprocessing' } },
    at: '2026-02-12T00:00:00.000Z',
  });
  // Wrong target status
  audit.insert({
    entityType: 'tray',
    entityId: 'tray-3',
    action: 'update',
    changes: { status: { from: 'needs_reprocessing', to: 'sterile' } },
    at: '2026-02-15T00:00:00.000Z',
  });

  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-02-01&endDate=2026-02-28',
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.traysReprocessed, 2);
});

test('FR-024 counts expiringSoonCount from currently-sterile trays expiring within 7 days of today, regardless of the chosen date range', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const trays = app.store.collection('trays');

  trays.insert({ status: 'sterile', sterileExpiryDate: isoOffsetDays(3) });
  trays.insert({ status: 'sterile', sterileExpiryDate: isoOffsetDays(0) }); // today, inclusive
  trays.insert({ status: 'sterile', sterileExpiryDate: isoOffsetDays(7) }); // horizon, inclusive
  trays.insert({ status: 'sterile', sterileExpiryDate: isoOffsetDays(8) }); // too far, excluded
  trays.insert({ status: 'sterile', sterileExpiryDate: isoOffsetDays(-1) }); // already past, excluded
  trays.insert({ status: 'in_load', sterileExpiryDate: isoOffsetDays(3) }); // not sterile, excluded

  // Chosen range is unrelated to today, to prove expiringSoonCount ignores it
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2020-01-01&endDate=2020-01-02',
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.expiringSoonCount, 3);
});

test('FR-024 always includes all four keys in the response', async () => {
  const app = await createApp();
  const cookie = await signInAs(app, 'supervisor');
  const res = await app.inject(
    'GET',
    '/api/dashboard?startDate=2026-01-01&endDate=2026-01-31',
    {},
    { cookie },
  );
  assert.equal(res.status, 200);
  assert.ok('loadsRun' in res.body);
  assert.ok('failedPercentage' in res.body);
  assert.ok('traysReprocessed' in res.body);
  assert.ok('expiringSoonCount' in res.body);
});

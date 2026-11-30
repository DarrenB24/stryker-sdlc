import { test } from 'node:test';
import assert from 'node:assert/strict';
import { validateResearcherLimits } from '../routes/booking-limits.js';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

function makeEquipment(app, overrides = {}) {
  return app.store.collection('equipment').insert({
    assetTag: 'EQ-001',
    name: 'Microscope',
    category: 'Imaging',
    location: 'Room 1',
    calibrationIntervalDays: 365,
    lastCalibrationDate: '2026-01-01',
    calibrationDueDate: '2027-01-01',
    status: 'available',
    ...overrides,
  });
}

async function makeResearcher(app) {
  const user = app.store.collection('users').insert({
    email: `researcher-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'x',
    role: 'researcher',
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const { cookie } = await startSession(app.store, user.id);
  return { user, cookie };
}

test('FR-011 researcher booking over 8 hours is refused on endTime', () => {
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: '2026-01-01T09:00:00.000Z',
    endTime: '2026-01-01T18:00:01.000Z',
    now: '2026-01-01T00:00:00.000Z',
    unendedBookingCountForUser: 0,
  });
  assert.equal(result.ok, false);
  assert.equal(result.field, 'endTime');
});

test('FR-011 researcher booking exactly 8 hours is accepted', () => {
  const start = '2026-01-01T09:00:00.000Z';
  const end = new Date(new Date(start).getTime() + 8 * 60 * 60 * 1000).toISOString();
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: start,
    endTime: end,
    now: '2026-01-01T00:00:00.000Z',
    unendedBookingCountForUser: 0,
  });
  assert.deepEqual(result, { ok: true });
});

test('FR-011 researcher start more than 30 days out is refused on startTime', () => {
  const now = '2026-01-01T00:00:00.000Z';
  const start = new Date(new Date(now).getTime() + 30 * 24 * 60 * 60 * 1000 + 1).toISOString();
  const end = new Date(new Date(start).getTime() + 60 * 60 * 1000).toISOString();
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: start,
    endTime: end,
    now,
    unendedBookingCountForUser: 0,
  });
  assert.equal(result.ok, false);
  assert.equal(result.field, 'startTime');
});

test('FR-011 researcher start exactly 30 days out is accepted', () => {
  const now = '2026-01-01T00:00:00.000Z';
  const start = new Date(new Date(now).getTime() + 30 * 24 * 60 * 60 * 1000).toISOString();
  const end = new Date(new Date(start).getTime() + 60 * 60 * 1000).toISOString();
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: start,
    endTime: end,
    now,
    unendedBookingCountForUser: 0,
  });
  assert.deepEqual(result, { ok: true });
});

test('FR-011 researcher with 3 unended bookings is refused with no field', () => {
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: '2026-01-01T09:00:00.000Z',
    endTime: '2026-01-01T10:00:00.000Z',
    now: '2026-01-01T00:00:00.000Z',
    unendedBookingCountForUser: 3,
  });
  assert.equal(result.ok, false);
  assert.equal(result.field, undefined);
});

test('FR-011 researcher with 2 unended bookings is accepted', () => {
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: '2026-01-01T09:00:00.000Z',
    endTime: '2026-01-01T10:00:00.000Z',
    now: '2026-01-01T00:00:00.000Z',
    unendedBookingCountForUser: 2,
  });
  assert.deepEqual(result, { ok: true });
});

test('FR-011 researcher within all limits is accepted', () => {
  const result = validateResearcherLimits({
    role: 'researcher',
    startTime: '2026-01-01T09:00:00.000Z',
    endTime: '2026-01-01T12:00:00.000Z',
    now: '2026-01-01T00:00:00.000Z',
    unendedBookingCountForUser: 1,
  });
  assert.deepEqual(result, { ok: true });
});

test('FR-011 technician bypasses duration, start-date and count limits', () => {
  const now = '2026-01-01T00:00:00.000Z';
  const start = new Date(new Date(now).getTime() + 60 * 24 * 60 * 60 * 1000).toISOString();
  const end = new Date(new Date(start).getTime() + 20 * 60 * 60 * 1000).toISOString();
  const result = validateResearcherLimits({
    role: 'technician',
    startTime: start,
    endTime: end,
    now,
    unendedBookingCountForUser: 5,
  });
  assert.deepEqual(result, { ok: true });
});

test('FR-011 POST /api/bookings refuses a researcher booking over 8 hours, naming the field and the rule', async () => {
  const app = await createApp();
  const item = makeEquipment(app);
  const { cookie } = await makeResearcher(app);

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-11-25T09:00', endTime: '2026-11-25T17:15' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot exceed 8 hours.');
  assert.equal(res.body.field, 'endTime');
});

test('FR-011 POST /api/bookings refuses a researcher start more than 30 days out, naming the field and the rule', async () => {
  const app = await createApp();
  const item = makeEquipment(app);
  const { cookie } = await makeResearcher(app);

  const res = await app.inject(
    'POST',
    '/api/bookings',
    { itemId: item.id, startTime: '2026-12-25T09:00', endTime: '2026-12-25T10:00' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Researcher bookings cannot start more than 30 days from now.');
  assert.equal(res.body.field, 'startTime');
});

test('FR-011 lab_manager bypasses duration, start-date and count limits', () => {
  const now = '2026-01-01T00:00:00.000Z';
  const start = new Date(new Date(now).getTime() + 60 * 24 * 60 * 60 * 1000).toISOString();
  const end = new Date(new Date(start).getTime() + 20 * 60 * 60 * 1000).toISOString();
  const result = validateResearcherLimits({
    role: 'lab_manager',
    startTime: start,
    endTime: end,
    now,
    unendedBookingCountForUser: 5,
  });
  assert.deepEqual(result, { ok: true });
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { renderCalibrationForm } from '../public/features/calibration-record.js';

function sidHeader(cookie) {
  return { cookie: cookie.split(';')[0] };
}

async function makeUser(store, role, email) {
  const passwordHash = await hashPassword('Password123!');
  const user = store.collection('users').insert({
    email,
    passwordHash,
    role,
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const { cookie } = startSession(store, user.id);
  return { user, headers: sidHeader(cookie) };
}

function computeDueDate(dateStr, intervalDays) {
  const [y, m, d] = dateStr.slice(0, 10).split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() + intervalDays);
  return dt.toISOString();
}

function seedEquipment(store, overrides = {}) {
  return store.collection('equipment').insert({
    name: 'Test Scale',
    status: 'available',
    calibrationIntervalDays: 30,
    calibrationDueDate: '2025-01-01T00:00:00.000Z',
    ...overrides,
  });
}

test('FR-018 Pass records a calibration and sets the due date to date plus calibration interval', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech1@example.com');
  const item = seedEquipment(app.store, { calibrationIntervalDays: 30 });

  const date = '2026-02-01';
  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date, result: 'Pass', certificateReference: 'CERT-001' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.equipment.calibrationDueDate, computeDueDate(date, 30));
  assert.equal(res.body.calibration.result, 'Pass');
});

test('FR-018 Pass on an item that was Out of service sets its status to Available', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech2@example.com');
  const item = seedEquipment(app.store, { status: 'out_of_service', calibrationIntervalDays: 30 });

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-002' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.equipment.status, 'available');
});

test('FR-018 Fail sets the item to Out of service and leaves the due date unchanged', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech3@example.com');
  const originalDueDate = '2025-06-01T00:00:00.000Z';
  const item = seedEquipment(app.store, { status: 'available', calibrationDueDate: originalDueDate });

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Fail', certificateReference: 'CERT-003' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.equipment.status, 'out_of_service');
  assert.equal(res.body.equipment.calibrationDueDate, originalDueDate);
});

test('FR-018 a result that is neither Pass nor Fail is refused naming the field and the rule', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech4@example.com');
  const item = seedEquipment(app.store);

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Maybe', certificateReference: 'CERT-004' },
    headers
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, "Invalid value for field 'result': must be 'Pass' or 'Fail'");
});

test('FR-018 a calibration submitted without a certificate reference is refused', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech5@example.com');
  const item = seedEquipment(app.store);

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass' },
    headers
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: certificateReference');
});

test('FR-018 a user who is not a technician is refused when trying to record a calibration', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'researcher', 'researcher1@example.com');
  const item = seedEquipment(app.store);

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-005' },
    headers
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
});

test('FR-018 a signed-out caller is refused when trying to record a calibration', async () => {
  const app = await createApp();
  const item = seedEquipment(app.store);

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-006' },
    {}
  );

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('FR-018 recording a calibration for a nonexistent item is refused with 404', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech6@example.com');

  const res = await app.inject(
    'POST',
    `/api/equipment/does-not-exist/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-007' },
    headers
  );

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Equipment not found');
});

test('FR-018 a 2026-01-01 Pass with a 90-day calibration interval sets the due date to 2026-04-01', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech7@example.com');
  const item = seedEquipment(app.store, { calibrationIntervalDays: 90 });

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-01-01', result: 'Pass', certificateReference: 'CERT-008' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.equipment.calibrationDueDate, '2026-04-01T00:00:00.000Z');
});

test('FR-018 a recorded calibration is retained and remains retrievable, never deleted', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech8@example.com');
  const item = seedEquipment(app.store);

  const res = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-009' },
    headers
  );
  const calibrationId = res.body.calibration.id;

  const stored = app.store.collection('calibrations').get(calibrationId);
  assert.ok(stored);
  assert.equal(stored.certificateReference, 'CERT-009');

  const forItem = app.store.collection('calibrations').all({ itemId: item.id });
  assert.ok(forItem.some((c) => c.id === calibrationId));
});

test('FR-018 a recorded calibration remains retrievable after later activity and is never hard-deleted', async () => {
  const app = await createApp();
  const { headers } = await makeUser(app.store, 'technician', 'tech9@example.com');
  const item = seedEquipment(app.store);

  const first = await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-02-01', result: 'Pass', certificateReference: 'CERT-010' },
    headers
  );
  const calibrationId = first.body.calibration.id;

  await app.inject(
    'POST',
    `/api/equipment/${item.id}/calibrations`,
    { date: '2026-03-01', result: 'Fail', certificateReference: 'CERT-011' },
    headers
  );

  const stillStored = app.store.collection('calibrations').get(calibrationId);
  assert.ok(stillStored);
  assert.equal(stillStored.id, calibrationId);
});

test('FR-018 renders nothing when the caller is not a technician', () => {
  const result = renderCalibrationForm({ id: 'eq1', status: 'available' }, { role: 'researcher' });
  assert.equal(result, '');
});

test('FR-018 shows the form heading and hint and no form when no item is selected', () => {
  const result = renderCalibrationForm(null, { role: 'technician' });
  assert.match(result, /class="card"/);
  assert.match(result, /Record a calibration for this item/);
  assert.match(result, /Select an item in the catalog to record a calibration for it\./);
  assert.doesNotMatch(result, /<form/);
});

test('FR-018 shows the calibration form with its fields and submit button when an item is selected', () => {
  const item = { id: 'eq1', status: 'available', calibrationDueDate: '2026-04-01T00:00:00.000Z' };
  const result = renderCalibrationForm(item, { role: 'technician' });

  assert.match(result, /class="card"/);
  assert.match(result, /Record a calibration for this item/);
  assert.match(result, /<form/);
  assert.match(result, /<input[^>]*type="date"[^>]*name="date"/);
  assert.match(result, /<select[^>]*name="result"/);
  assert.match(result, /<option value="Pass">/);
  assert.match(result, /<option value="Fail">/);
  assert.match(result, /<input[^>]*type="text"[^>]*name="certificateReference"/);
  assert.match(result, /<button type="submit">[^<]*Record calibration/);
});

test('FR-018 shows a field-level error for an invalid result value', () => {
  const item = { id: 'eq1', status: 'available' };
  const message = "Invalid value for field 'result': must be 'Pass' or 'Fail'";
  const result = renderCalibrationForm(item, { role: 'technician', errors: { result: message } });

  assert.match(result, /class="error/);
  assert.ok(result.includes(message));
});

test('FR-018 shows a field-level error for a missing certificate reference', () => {
  const item = { id: 'eq1', status: 'available' };
  const message = 'Missing required field: certificateReference';
  const result = renderCalibrationForm(item, { role: 'technician', errors: { certificateReference: message } });

  assert.match(result, /class="error/);
  assert.ok(result.includes(message));
});

test('FR-018 shows a general error message when the item is not found', () => {
  const item = { id: 'eq1', status: 'available' };
  const message = 'Equipment not found';
  const result = renderCalibrationForm(item, { role: 'technician', errors: { general: message } });

  assert.match(result, /class="error/);
  assert.ok(result.includes(message));
});

test('FR-018 shows no error elements when there are no errors', () => {
  const item = { id: 'eq1', status: 'available' };
  const result = renderCalibrationForm(item, { role: 'technician', errors: {} });

  assert.doesNotMatch(result, /class="error/);
});

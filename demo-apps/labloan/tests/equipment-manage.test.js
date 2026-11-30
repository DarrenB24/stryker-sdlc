import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { computeDueDate, validateAssetTag as routeValidateAssetTag } from '../routes/equipment-manage.js';
import equipmentManageFeature, {
  validateAssetTag as uiValidateAssetTag,
  validateEquipmentFields,
  renderAddForm,
  renderEditForm,
  addSuccessMessage,
  editSuccessMessage,
} from '../public/features/equipment-manage.js';

async function createUserWithRole(store, role, email) {
  const passwordHash = await hashPassword('Password123!');
  return store.collection('users').insert({ email, passwordHash, role });
}

async function cookieFor(store, user) {
  const { cookie } = await startSession(store, user.id);
  return cookie.split(';')[0];
}

function validEquipmentBody(overrides = {}) {
  return {
    assetTag: 'AB-1234',
    name: 'Microscope',
    category: 'Optics',
    location: 'Lab A',
    calibrationIntervalDays: 90,
    lastCalibrationDate: '2026-01-01',
    ...overrides,
  };
}

function hasInputWithAttrs(html, attrs) {
  const lookaheads = attrs.map(([k, v]) => `(?=[^>]*${k}="${v.replace(/"/g, '\\"')}")`).join('');
  const re = new RegExp(`<input${lookaheads}[^>]*>`);
  return re.test(html);
}

function hasFormWithId(html, id) {
  const re = new RegExp(`<form(?=[^>]*id="${id}")[^>]*>`);
  return re.test(html);
}

// ---------- Pure helper tests: routes/equipment-manage.js ----------

test('FR-007: computeDueDate adds the calibration interval in days to the last calibration date', () => {
  assert.equal(computeDueDate('2026-01-01', 90), '2026-04-01');
});

test('FR-007: computeDueDate works across month/year boundaries', () => {
  assert.equal(computeDueDate('2026-12-15', 30), '2027-01-14');
});

test('FR-007: validateAssetTag (route) accepts 3-20 letters/digits/hyphens', () => {
  assert.equal(routeValidateAssetTag('AB-1234'), null);
  assert.equal(routeValidateAssetTag('abc'), null);
  assert.equal(routeValidateAssetTag('A'.repeat(20)), null);
});

test('FR-007: validateAssetTag (route) rejects tags outside 3-20 chars or with invalid characters', () => {
  const msg = 'Invalid assetTag: must be 3-20 letters, digits or hyphens';
  assert.equal(routeValidateAssetTag('AB'), msg);
  assert.equal(routeValidateAssetTag('A'.repeat(21)), msg);
  assert.equal(routeValidateAssetTag('AB_123'), msg);
  assert.equal(routeValidateAssetTag('AB 123'), msg);
});

// ---------- POST /api/equipment ----------

test('FR-007: a lab manager adding valid equipment creates it as Available with the correct due date', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager1@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject('POST', '/api/equipment', validEquipmentBody(), { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'available');
  assert.equal(res.body.calibrationDueDate, '2026-04-01');
  assert.equal(res.body.assetTag, 'AB-1234');
  assert.ok(res.body.id);
});

test('FR-007: a last calibration date of 2026-01-01 and interval of 90 days sets due date to 2026-04-01', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager2@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ lastCalibrationDate: '2026-01-01', calibrationIntervalDays: 90 }),
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.calibrationDueDate, '2026-04-01');
});

test('FR-007: refuses an assetTag outside 3-20 characters or with invalid characters, naming the field', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager3@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'A_B' }), { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid assetTag: must be 3-20 letters, digits or hyphens');
});

test('FR-007: refuses an assetTag already used by another item, including a retired one', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager4@example.com');
  const cookie = await cookieFor(app.store, manager);

  const first = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'RET-001' }), { cookie });
  assert.equal(first.status, 200);

  app.store.collection('equipment').update(first.body.id, { status: 'retired' });

  const dup = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ assetTag: 'RET-001', name: 'Another Device' }),
    { cookie }
  );

  assert.equal(dup.status, 400);
  assert.equal(dup.body.error, 'assetTag already in use');
});

test('FR-007: refuses creation when a required field is missing', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager5@example.com');
  const cookie = await cookieFor(app.store, manager);

  const body = validEquipmentBody();
  delete body.name;

  const res = await app.inject('POST', '/api/equipment', body, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: name');
});

test('FR-007: refuses creation with an invalid calibrationIntervalDays', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager6@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ calibrationIntervalDays: -5 }),
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid calibrationIntervalDays: must be a positive integer');
});

test('FR-007: refuses creation with an invalid lastCalibrationDate', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager7@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ lastCalibrationDate: '2026-13-40' }),
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid lastCalibrationDate: must be a valid date (YYYY-MM-DD)');
});

test('FR-007: a user who is not a lab manager is refused when adding equipment', async () => {
  const app = await createApp();
  const auditor = await createUserWithRole(app.store, 'auditor', 'auditor1@example.com');
  const cookie = await cookieFor(app.store, auditor);

  const res = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'NOAUTH1' }), { cookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-007: an unauthenticated request to add equipment is refused', async () => {
  const app = await createApp();

  const res = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'NOAUTH2' }), {});

  assert.equal(res.status, 403);
});

test('FR-007: creating equipment writes an audit entry recording the created fields', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager8@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'AUD-0001' }), { cookie });
  assert.equal(res.status, 200);

  const entries = app.store.collection('audit').all({ entityType: 'Equipment', entityId: res.body.id });
  assert.ok(entries.length >= 1);
  assert.equal(entries[0].action, 'create');
  assert.equal(entries[0].actorId, manager.id);
});

// ---------- PATCH /api/equipment/:id ----------

test('FR-007: editing name, category, location saves the changes without recalculating the due date', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager9@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'EDIT-001' }), { cookie });
  const originalDue = created.body.calibrationDueDate;

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { name: 'New Name', category: 'New Category', location: 'New Location' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.name, 'New Name');
  assert.equal(res.body.category, 'New Category');
  assert.equal(res.body.location, 'New Location');
  assert.equal(res.body.calibrationDueDate, originalDue);
});

test('FR-007: editing the calibration interval recalculates the due date', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager10@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ assetTag: 'EDIT-002', lastCalibrationDate: '2026-01-01', calibrationIntervalDays: 90 }),
    { cookie }
  );
  assert.equal(created.body.calibrationDueDate, '2026-04-01');

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { calibrationIntervalDays: 30 },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.calibrationDueDate, '2026-01-31');
});

test('FR-007: editing the last calibration date recalculates the due date', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager11@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ assetTag: 'EDIT-003', lastCalibrationDate: '2026-01-01', calibrationIntervalDays: 90 }),
    { cookie }
  );

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { lastCalibrationDate: '2026-02-01' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.calibrationDueDate, '2026-05-02');
});

test('FR-007: returns 404 when editing equipment that does not exist', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager12@example.com');
  const cookie = await cookieFor(app.store, manager);

  const res = await app.inject('PATCH', '/api/equipment/does-not-exist', { name: 'X' }, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Equipment not found');
});

test('FR-007: a user who is not a lab manager is refused when editing equipment', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager13@example.com');
  const managerCookie = await cookieFor(app.store, manager);
  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'EDIT-004' }), {
    cookie: managerCookie,
  });

  const other = await createUserWithRole(app.store, 'auditor', 'auditor2@example.com');
  const otherCookie = await cookieFor(app.store, other);

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { name: 'Hacked Name' },
    { cookie: otherCookie }
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Forbidden');
});

test('FR-007: editing with an assetTag already used by another item is refused, naming the field', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager14@example.com');
  const cookie = await cookieFor(app.store, manager);

  const first = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'DUPE-001' }), { cookie });
  const second = await app.inject(
    'POST',
    '/api/equipment',
    validEquipmentBody({ assetTag: 'DUPE-002', name: 'Second Device' }),
    { cookie }
  );

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${second.body.id}`,
    { assetTag: 'DUPE-001' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'assetTag already in use');
  assert.ok(first.body.id);
});

test('FR-007: editing an item with its own unchanged assetTag succeeds (not treated as a duplicate)', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager15@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'SAME-001' }), { cookie });

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { assetTag: 'SAME-001', name: 'Renamed' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.assetTag, 'SAME-001');
  assert.equal(res.body.name, 'Renamed');
});

test('FR-007: editing with an invalid assetTag format is refused, naming the field', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager16@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'VALID-01' }), { cookie });

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { assetTag: '!!' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid assetTag: must be 3-20 letters, digits or hyphens');
});

test('FR-007: editing with an invalid calibrationIntervalDays is refused', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager17@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'BADINT-01' }), { cookie });

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { calibrationIntervalDays: 0 },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid calibrationIntervalDays: must be a positive integer');
});

test('FR-007: editing with an invalid lastCalibrationDate is refused', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager18@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'BADDATE-01' }), { cookie });

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { lastCalibrationDate: 'not-a-date' },
    { cookie }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Invalid lastCalibrationDate: must be a valid date (YYYY-MM-DD)');
});

test('FR-007: editing equipment writes an audit entry recording the changed fields', async () => {
  const app = await createApp();
  const manager = await createUserWithRole(app.store, 'lab_manager', 'manager19@example.com');
  const cookie = await cookieFor(app.store, manager);

  const created = await app.inject('POST', '/api/equipment', validEquipmentBody({ assetTag: 'AUD-0002' }), { cookie });

  const res = await app.inject(
    'PATCH',
    `/api/equipment/${created.body.id}`,
    { location: 'New Lab Location' },
    { cookie }
  );
  assert.equal(res.status, 200);

  const entries = app.store.collection('audit').all({ entityType: 'Equipment', entityId: created.body.id, action: 'update' });
  assert.ok(entries.length >= 1);
  assert.equal(entries[0].actorId, manager.id);
});

// ---------- UI pure function tests: public/features/equipment-manage.js ----------

test('FR-007: UI validateAssetTag accepts valid tags and rejects invalid ones with the exact message', () => {
  assert.equal(uiValidateAssetTag('AB-1234'), null);
  assert.equal(uiValidateAssetTag('A1'), 'Invalid assetTag: must be 3-20 letters, digits or hyphens');
  assert.equal(uiValidateAssetTag('bad tag!'), 'Invalid assetTag: must be 3-20 letters, digits or hyphens');
});

test('FR-007: validateEquipmentFields reports errors for missing required fields', () => {
  const errors = validateEquipmentFields({});
  assert.ok(errors.assetTag);
  assert.ok(errors.name);
  assert.ok(errors.category);
  assert.ok(errors.location);
  assert.ok(errors.calibrationIntervalDays);
  assert.ok(errors.lastCalibrationDate);
});

test('FR-007: validateEquipmentFields reports the exact assetTag format error', () => {
  const errors = validateEquipmentFields({
    assetTag: 'bad!',
    name: 'Microscope',
    category: 'Optics',
    location: 'Lab A',
    calibrationIntervalDays: 90,
    lastCalibrationDate: '2026-01-01',
  });
  assert.equal(errors.assetTag, 'Invalid assetTag: must be 3-20 letters, digits or hyphens');
});

test('FR-007: validateEquipmentFields returns no errors when all fields are valid', () => {
  const errors = validateEquipmentFields({
    assetTag: 'AB-1234',
    name: 'Microscope',
    category: 'Optics',
    location: 'Lab A',
    calibrationIntervalDays: 90,
    lastCalibrationDate: '2026-01-01',
  });
  assert.deepEqual(errors, {});
});

test('FR-007: renderAddForm contains the add form with its named inputs and submit button', () => {
  const output = renderAddForm();

  assert.ok(hasFormWithId(output, 'equipment-add-form'));
  assert.ok(hasInputWithAttrs(output, [['name', 'assetTag']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'name']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'category']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'location']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'calibrationIntervalDays'], ['type', 'number']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'lastCalibrationDate'], ['type', 'date']]));
  assert.ok(output.includes('Add equipment'));
});

test('FR-007: renderAddForm shows field-level validation error messages', () => {
  const output = renderAddForm(
    {},
    { assetTag: 'Invalid assetTag: must be 3-20 letters, digits or hyphens', name: 'Name is required' }
  );

  assert.ok(output.includes('Invalid assetTag: must be 3-20 letters, digits or hyphens'));
  assert.ok(output.includes('Name is required'));
});

test('FR-007: renderEditForm contains the edit form with its named inputs and submit button', () => {
  const item = {
    id: 'eq-1',
    assetTag: 'AB-1234',
    name: 'Microscope',
    category: 'Optics',
    location: 'Lab A',
    calibrationIntervalDays: 90,
    lastCalibrationDate: '2026-01-01',
    calibrationDueDate: '2026-04-01',
    status: 'available',
  };
  const output = renderEditForm(item);

  assert.ok(hasFormWithId(output, 'equipment-edit-form'));
  assert.ok(hasInputWithAttrs(output, [['name', 'assetTag']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'name']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'category']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'location']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'calibrationIntervalDays'], ['type', 'number']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'lastCalibrationDate'], ['type', 'date']]));
  assert.ok(output.includes('Save changes'));
});

test('FR-007: renderEditForm pre-fills inputs from the item when no override values are given', () => {
  const item = {
    id: 'eq-2',
    assetTag: 'CD-5678',
    name: 'Centrifuge',
    category: 'Lab Equipment',
    location: 'Room 2',
    calibrationIntervalDays: 60,
    lastCalibrationDate: '2026-02-01',
    calibrationDueDate: '2026-04-02',
    status: 'available',
  };
  const output = renderEditForm(item);

  assert.ok(hasInputWithAttrs(output, [['name', 'assetTag'], ['value', 'CD-5678']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'name'], ['value', 'Centrifuge']]));
});

test('FR-007: renderEditForm prefers values over the item when a field is overridden', () => {
  const item = {
    id: 'eq-3',
    assetTag: 'EF-9999',
    name: 'Old Name',
    category: 'Cat',
    location: 'Loc',
    calibrationIntervalDays: 30,
    lastCalibrationDate: '2026-01-01',
    calibrationDueDate: '2026-01-31',
    status: 'available',
  };
  const output = renderEditForm(item, { name: 'New Name' });

  assert.ok(hasInputWithAttrs(output, [['name', 'name'], ['value', 'New Name']]));
  assert.ok(hasInputWithAttrs(output, [['name', 'assetTag'], ['value', 'EF-9999']]));
});

test('FR-007: renderEditForm shows field-level validation error messages', () => {
  const item = {
    id: 'eq-4',
    assetTag: 'GH-1111',
    name: 'Item',
    category: 'Cat',
    location: 'Loc',
    calibrationIntervalDays: 30,
    lastCalibrationDate: '2026-01-01',
    calibrationDueDate: '2026-01-31',
    status: 'available',
  };
  const output = renderEditForm(item, {}, { location: 'Location is required' });

  assert.ok(output.includes('Location is required'));
});

test('FR-007: addSuccessMessage reports the Available status and due date', () => {
  assert.equal(addSuccessMessage('2026-04-01'), 'Equipment added — status Available, due 2026-04-01');
});

test('FR-007: editSuccessMessage reports that the due date is recalculated when needed', () => {
  assert.equal(
    editSuccessMessage(),
    'Changes saved — the due date is recalculated if the interval or last calibration date changed'
  );
});

test('FR-007: the equipment-manage feature module exposes the expected metadata and mount function', () => {
  assert.equal(equipmentManageFeature.id, 'equipment-manage');
  assert.equal(equipmentManageFeature.screen, 'catalog');
  assert.equal(equipmentManageFeature.title, 'Add & edit equipment');
  assert.equal(equipmentManageFeature.order, 20);
  assert.equal(typeof equipmentManageFeature.mount, 'function');
});

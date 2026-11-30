// Equipment catalog: lab managers add and edit equipment records.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

const EDITABLE_FIELDS = ['assetTag', 'name', 'category', 'location', 'calibrationIntervalDays', 'lastCalibrationDate'];

// FR-007: only a lab manager may add or edit equipment.
function requireLabManager(store, req) {
  const user = sessionUser(store, req);
  if (!user) throw new HttpError(403, 'Forbidden');
  // FR-005: a refused out-of-role request must leave an audit record of the attempt.
  if (user.role !== 'lab_manager') {
    audit(store, { actorId: user.id, entityType: 'user', entityId: user.id, action: 'access-denied', before: {}, after: { path: req.path, method: req.method } });
    throw new HttpError(403, 'Forbidden');
  }
  return user;
}

// FR-007: calibration due date = last calibration date + interval days (UTC-safe).
export function computeDueDate(lastCalibrationDate, calibrationIntervalDays) {
  const [y, m, d] = String(lastCalibrationDate).split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  date.setUTCDate(date.getUTCDate() + Number(calibrationIntervalDays));
  return date.toISOString().slice(0, 10);
}

// FR-007: assetTag must be 3-20 letters, digits or hyphens.
export function validateAssetTag(assetTag) {
  return /^[A-Za-z0-9-]{3,20}$/.test(String(assetTag)) ? null : 'Invalid assetTag: must be 3-20 letters, digits or hyphens';
}

function validateCalibrationIntervalDays(value) {
  return Number.isInteger(Number(value)) && Number(value) > 0 ? null : 'Invalid calibrationIntervalDays: must be a positive integer';
}

function validateLastCalibrationDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value))) return 'Invalid lastCalibrationDate: must be a valid date (YYYY-MM-DD)';
  const [y, m, d] = String(value).split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  const valid = date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
  return valid ? null : 'Invalid lastCalibrationDate: must be a valid date (YYYY-MM-DD)';
}

// FR-007: assetTag must be unique across every item, including retired ones.
function assertAssetTagUnique(store, assetTag, excludeId) {
  const inUse = store.collection('equipment').all().some(row => row.assetTag === assetTag && row.id !== excludeId);
  if (inUse) throw new HttpError(400, 'assetTag already in use');
}

export default function register(router, store) {
  router.post('/api/equipment', (req) => {
    const user = requireLabManager(store, req);
    const { body } = req;
    requireFields(body, EDITABLE_FIELDS);

    const tagError = validateAssetTag(body.assetTag);
    if (tagError) throw new HttpError(400, tagError);
    assertAssetTagUnique(store, body.assetTag);

    const intervalError = validateCalibrationIntervalDays(body.calibrationIntervalDays);
    if (intervalError) throw new HttpError(400, intervalError);

    const dateError = validateLastCalibrationDate(body.lastCalibrationDate);
    if (dateError) throw new HttpError(400, dateError);

    const calibrationIntervalDays = Number(body.calibrationIntervalDays);
    const calibrationDueDate = computeDueDate(body.lastCalibrationDate, calibrationIntervalDays);
    const created = store.collection('equipment').insert({
      assetTag: body.assetTag,
      name: body.name,
      category: body.category,
      location: body.location,
      calibrationIntervalDays,
      lastCalibrationDate: body.lastCalibrationDate,
      calibrationDueDate,
      status: 'available',
    });
    audit(store, { actorId: user.id, entityType: 'Equipment', entityId: created.id, action: 'create', before: {}, after: created });
    return created;
  });

  router.patch('/api/equipment/:id', (req) => {
    const user = requireLabManager(store, req);
    const { id } = req.params;
    const existing = store.collection('equipment').get(id);
    if (!existing) throw new HttpError(404, 'Equipment not found');

    const { body } = req;
    const patch = {};

    if (body.assetTag !== undefined) {
      const tagError = validateAssetTag(body.assetTag);
      if (tagError) throw new HttpError(400, tagError);
      assertAssetTagUnique(store, body.assetTag, id);
      patch.assetTag = body.assetTag;
    }
    if (body.name !== undefined) patch.name = body.name;
    if (body.category !== undefined) patch.category = body.category;
    if (body.location !== undefined) patch.location = body.location;
    if (body.calibrationIntervalDays !== undefined) {
      const intervalError = validateCalibrationIntervalDays(body.calibrationIntervalDays);
      if (intervalError) throw new HttpError(400, intervalError);
      patch.calibrationIntervalDays = Number(body.calibrationIntervalDays);
    }
    if (body.lastCalibrationDate !== undefined) {
      const dateError = validateLastCalibrationDate(body.lastCalibrationDate);
      if (dateError) throw new HttpError(400, dateError);
      patch.lastCalibrationDate = body.lastCalibrationDate;
    }

    // FR-007: recalculate the due date whenever the interval or last calibration date changed.
    if (body.calibrationIntervalDays !== undefined || body.lastCalibrationDate !== undefined) {
      const lastCalibrationDate = patch.lastCalibrationDate ?? existing.lastCalibrationDate;
      const calibrationIntervalDays = patch.calibrationIntervalDays ?? existing.calibrationIntervalDays;
      patch.calibrationDueDate = computeDueDate(lastCalibrationDate, calibrationIntervalDays);
    }

    const updated = store.collection('equipment').update(id, patch);
    audit(store, { actorId: user.id, entityType: 'Equipment', entityId: id, action: 'update', before: existing, after: updated });
    return updated;
  });
}

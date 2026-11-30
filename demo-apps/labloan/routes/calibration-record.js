// Calibration: record a result (Pass/Fail) for an equipment item and apply its effect.
import { HttpError, requireFields } from '../lib/router.js';
import { audit } from '../lib/accounts.js';
import { requireRole } from './auth.js';
import { updateBookingFlagsForItem } from './booking-flagging.js';

// Adds calibrationIntervalDays days (UTC) to the 'YYYY-MM-DD' prefix of date, returning an ISO string.
// FR-018: date math is UTC-safe so a calibration recorded on any timezone's "today" lands on the same day.
function addCalibrationInterval(date, intervalDays) {
  const [y, m, d] = String(date).slice(0, 10).split('-').map(Number);
  const due = new Date(Date.UTC(y, m - 1, d));
  due.setUTCDate(due.getUTCDate() + intervalDays);
  return due.toISOString();
}

export default function register(router, store) {
  router.post('/api/equipment/:id/calibrations', (req) => {
    const user = requireRole(req, store, ['technician']);

    requireFields(req.body, ['date', 'certificateReference']);

    // FR-018: result must be exactly 'Pass' or 'Fail'; missing result also fails this check.
    if (req.body.result !== 'Pass' && req.body.result !== 'Fail') {
      throw new HttpError(400, "Invalid value for field 'result': must be 'Pass' or 'Fail'");
    }

    const item = store.collection('equipment').get(req.params.id);
    if (!item) throw new HttpError(404, 'Equipment not found');

    // FR-018: the Calibration record is immutable and retained indefinitely - no edit/delete route exists.
    const calibration = store.collection('calibrations').insert({
      itemId: item.id,
      date: req.body.date,
      result: req.body.result,
      certificateReference: req.body.certificateReference,
      performedBy: user.id,
    });

    audit(store, {
      actorId: user.id,
      entityType: 'Calibration',
      entityId: calibration.id,
      action: 'create',
      before: {},
      after: {
        itemId: item.id,
        date: req.body.date,
        result: req.body.result,
        certificateReference: req.body.certificateReference,
        performedBy: user.id,
      },
    });

    const patch = {};
    if (req.body.result === 'Pass') {
      // FR-018: a Pass pushes the due date forward and restores availability if it was out of service.
      patch.calibrationDueDate = addCalibrationInterval(req.body.date, item.calibrationIntervalDays);
      if (item.status === 'out_of_service') patch.status = 'available';
    } else {
      // FR-018: a Fail takes the item out of service; the due date is left unchanged.
      patch.status = 'out_of_service';
    }

    const updatedItem = Object.keys(patch).length ? store.collection('equipment').update(item.id, patch) : item;

    for (const field of ['status', 'calibrationDueDate']) {
      if (field in patch && updatedItem[field] !== item[field]) {
        audit(store, {
          actorId: user.id,
          entityType: 'Equipment',
          entityId: item.id,
          action: 'update',
          before: { [field]: item[field] },
          after: { [field]: updatedItem[field] },
        });
      }
    }

    updateBookingFlagsForItem(store, item.id, updatedItem.calibrationDueDate);

    return { calibration, equipment: updatedItem };
  });
}

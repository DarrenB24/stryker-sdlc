// FEAT-03 / FR-011: a researcher, technician or lab manager books an available item.
import { HttpError, requireFields } from '../lib/router.js';
import { requireUser, requireRole } from './auth.js';
import { audit } from '../lib/accounts.js';
import validateResearcherLimits from './booking-limits.js';

const TIME_ZONE = process.env.LABLOAN_TIMEZONE || 'America/Detroit';

const LOCAL_FORMAT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?(Z|[+-]\d{2}:?\d{2})?$/;

// An input carrying its own 'Z' or numeric offset names an absolute instant rather than a
// local wall-clock time, so it needs no TIME_ZONE conversion.
function isAbsolute(str) {
  return /(Z|[+-]\d{2}:?\d{2})$/.test(str);
}

// A datetime string is "on a 15-minute boundary" when its minutes are a multiple of 15 and
// it names no partial seconds, whether it is a local wall-clock string or an absolute ISO instant.
function isQuarterHour(str) {
  if (!LOCAL_FORMAT.test(str)) return false;
  const match = str.match(/T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?/);
  const [, , minute, second, ms] = match;
  if (second !== undefined && second !== '00') return false;
  if (ms !== undefined && Number(ms) !== 0) return false;
  return Number(minute) % 15 === 0;
}

function localPartsAsUTCMs(str) {
  if (isAbsolute(str)) return new Date(str).getTime();
  const [datePart, timePart] = str.split('T');
  const [y, mo, d] = datePart.split('-').map(Number);
  const [h, mi, s = '0'] = timePart.split(':');
  return Date.UTC(y, mo - 1, d, Number(h), Number(mi), Number(s));
}

// Converts a local wall-clock string (in TIME_ZONE) to the matching UTC Date instant, or parses
// an absolute ISO instant directly.
function toUtcDate(localStr) {
  if (isAbsolute(localStr)) return new Date(localStr);
  const naive = new Date(localStr.length === 16 ? localStr + ':00Z' : localStr + 'Z');
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: TIME_ZONE, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(naive);
  const get = type => Number(parts.find(p => p.type === type).value);
  const zonedAsUtc = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'), get('second'));
  const offsetMs = zonedAsUtc - naive.getTime();
  return new Date(naive.getTime() - offsetMs);
}

export default function register(router, store) {
  router.post('/api/bookings', async (req, res) => {
    const user = await requireRole(req, store, ['researcher', 'technician', 'lab_manager']);
    requireFields(req.body, ['itemId', 'startTime', 'endTime']);
    const { itemId, startTime, endTime } = req.body;

    // FR-011: start/end must fall on 15-minute boundaries.
    if (!isQuarterHour(startTime)) throw new HttpError(400, 'startTime must be on a 15-minute boundary');
    if (!isQuarterHour(endTime)) throw new HttpError(400, 'endTime must be on a 15-minute boundary');

    // FR-011: end must be after start.
    if (localPartsAsUTCMs(endTime) <= localPartsAsUTCMs(startTime)) {
      throw new HttpError(400, 'endTime must be after startTime');
    }

    const item = store.collection('equipment').get(itemId);
    if (!item) throw new HttpError(400, 'itemId not found');
    // FR-011: the item's status must be Available.
    if (item.status !== 'available') throw new HttpError(400, 'Item is not available for booking.');

    const utcStart = toUtcDate(startTime);
    const utcEnd = toUtcDate(endTime);

    // FR-011: the slot must end on or before the item's calibration due date.
    const zonedEndDate = new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit' }).format(utcEnd);
    if (zonedEndDate > item.calibrationDueDate) {
      throw new HttpError(400, "This slot ends after the item's calibration due date");
    }

    // FR-011: no overlap with an existing active booking for the same item (back-to-back is accepted).
    const existing = store.collection('bookings').all({ itemId, status: 'active' });
    const overlaps = existing.some(b => utcStart.getTime() < new Date(b.endTime).getTime() && utcEnd.getTime() > new Date(b.startTime).getTime());
    if (overlaps) throw new HttpError(400, 'This slot overlaps an existing booking for this item.');

    // FR-011: researcher-only duration/date/count limits, delegated to booking-limits.js (TASK-007).
    const unendedBookingCountForUser = store.collection('bookings')
      .all({ userId: user.id, status: 'active' })
      .filter(b => new Date(b.endTime).getTime() > Date.now()).length;
    const result = validateResearcherLimits({
      role: user.role,
      startTime: utcStart.toISOString(),
      endTime: utcEnd.toISOString(),
      now: new Date().toISOString(),
      unendedBookingCountForUser,
    });
    // FR-011: refuse naming both the field and the rule when a researcher limit is exceeded.
    if (result.ok === false) {
      return res.status(400).json(result.field ? { error: result.message, field: result.field } : { error: result.message });
    }

    const created = store.collection('bookings').insert({
      itemId,
      userId: user.id,
      startTime: utcStart.toISOString(),
      endTime: utcEnd.toISOString(),
      status: 'active',
      cancelledBy: null,
      cancelReason: null,
      flagged: false,
      flagReason: null,
    });

    audit(store, {
      actorId: user.id,
      entityType: 'booking',
      entityId: created.id,
      action: 'create',
      before: {},
      after: { itemId: created.itemId, startTime: created.startTime, endTime: created.endTime, status: created.status },
    });

    return {
      booking: {
        id: created.id,
        itemId: created.itemId,
        userId: created.userId,
        startTime: created.startTime,
        endTime: created.endTime,
        status: created.status,
        flagged: created.flagged,
      },
    };
  });
}

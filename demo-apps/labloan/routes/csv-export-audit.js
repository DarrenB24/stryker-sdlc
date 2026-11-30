// CSV exports and the audit trail (lab manager / auditor only). Read-only: no route here or anywhere
// edits or deletes an audit entry, so the audit() helper's history stays intact indefinitely.
import { HttpError } from '../lib/router.js';
import { requireRole } from '../routes/auth.js';

function parseBound(value, endOfDay) {
  if (!value) return null;
  const result = new Date(`${value}T${endOfDay ? '23:59:59.999' : '00:00:00.000'}Z`);
  if (Number.isNaN(result.getTime())) throw new HttpError(400, 'Invalid date');
  return result;
}

function csvField(value) {
  const text = value === null || value === undefined ? '' : String(value);
  if (/[,"\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

function csvRow(values) {
  return values.map(csvField).join(',');
}

function sendCsv(res, filename, header, rows) {
  const lines = [csvRow(header), ...rows.map(csvRow)];
  res.header('Content-Disposition', `attachment; filename="${filename}"`);
  res.send(lines.join('\n'), 'text/csv; charset=utf-8');
}

export default function register(router, store) {
  router.get('/api/exports/bookings', (req, res) => {
    requireRole(req, store, ['lab_manager', 'auditor']);
    const rangeStart = parseBound(req.query?.startDate, false);
    const rangeEnd = parseBound(req.query?.endDate, true);

    const rows = store.collection('bookings').all()
      .filter(booking => {
        const end = new Date(booking.endTime).getTime();
        const start = new Date(booking.startTime).getTime();
        return end >= (rangeStart ? rangeStart.getTime() : -Infinity) && start <= (rangeEnd ? rangeEnd.getTime() : Infinity);
      })
      .sort((a, b) => new Date(a.startTime) - new Date(b.startTime))
      .map(booking => {
        const item = store.collection('equipment').get(booking.itemId);
        const bookerUser = store.collection('users').get(booking.userId);
        return [item?.assetTag ?? '', item?.name ?? '', bookerUser?.email ?? '', booking.startTime, booking.endTime, booking.status];
      });

    sendCsv(res, 'bookings.csv', ['itemAssetTag', 'itemName', 'bookerEmail', 'startTime', 'endTime', 'status'], rows);
  });

  router.get('/api/exports/calibrations', (req, res) => {
    requireRole(req, store, ['lab_manager', 'auditor']);
    const rangeStart = parseBound(req.query?.startDate, false);
    const rangeEnd = parseBound(req.query?.endDate, true);

    const rows = store.collection('calibrations').all()
      .filter(cal => {
        const date = new Date(cal.date).getTime();
        return date >= (rangeStart ? rangeStart.getTime() : -Infinity) && date <= (rangeEnd ? rangeEnd.getTime() : Infinity);
      })
      .sort((a, b) => new Date(a.date) - new Date(b.date))
      .map(cal => {
        const item = store.collection('equipment').get(cal.itemId);
        const performedByUser = store.collection('users').get(cal.performedBy);
        return [item?.assetTag ?? '', item?.name ?? '', cal.date, cal.result, cal.certificateReference, performedByUser?.email ?? ''];
      });

    sendCsv(res, 'calibrations.csv', ['itemAssetTag', 'itemName', 'date', 'result', 'certificateReference', 'performedByEmail'], rows);
  });

  router.get('/api/audit', (req, res) => {
    requireRole(req, store, ['lab_manager', 'auditor']);
    const { itemId, userId, startDate, endDate } = req.query || {};
    const rangeStart = parseBound(startDate, false);
    const rangeEnd = parseBound(endDate, true);

    const rows = [];
    for (const r of store.collection('audit').all()) {
      const base = { timestamp: r.at, userId: r.actorId, entityType: r.entityType, entityId: r.entityId };
      if (r.changes && typeof r.changes === 'object' && Object.keys(r.changes).length) {
        for (const field of Object.keys(r.changes)) {
          rows.push({ ...base, field, oldValue: r.changes[field].from ?? null, newValue: r.changes[field].to ?? null });
        }
      } else if (r.field !== undefined) {
        rows.push({ ...base, field: r.field, oldValue: r.oldValue ?? null, newValue: r.newValue ?? null });
      } else {
        rows.push({ ...base, field: null, oldValue: null, newValue: null });
      }
    }

    const filtered = rows.filter(row => {
      if (itemId && row.entityId !== itemId) return false;
      if (userId && row.userId !== userId) return false;
      const ts = new Date(row.timestamp).getTime();
      if (rangeStart && ts < rangeStart.getTime()) return false;
      if (rangeEnd && ts > rangeEnd.getTime()) return false;
      return true;
    });

    filtered.sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));
    res.json(filtered);
  });
}

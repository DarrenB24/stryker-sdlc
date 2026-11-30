// Read-only supervisor dashboard: aggregates loads/trays/audit into a date-ranged summary.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.get('/api/dashboard', (req) => {
    // FR-024: only a signed-in supervisor may view the dashboard
    const user = sessionUser(store, req);
    if (!user || user.role !== 'supervisor') {
      // FR-025: a role-restriction refusal is itself recorded in the audit trail
      audit(store, { actorId: user?.id ?? null, entityType: 'dashboard', entityId: null, action: 'view_dashboard_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    requireFields(req.query, ['startDate', 'endDate']);
    const { startDate, endDate } = req.query;
    // FR-024: a reversed range is rejected rather than silently swapped
    if (endDate < startDate) throw new HttpError(400, 'end date must be on or after the start date');

    const loads = store.collection('loads').all();
    const inRange = loads.filter(load => {
      if (load.physicalResult == null && load.chemicalResult == null) return false;
      const at = (load.releasedAt || load.failedAt || load.updatedAt || '').slice(0, 10);
      return at >= startDate && at <= endDate;
    });
    const loadsRun = inRange.length;
    const failedCount = inRange.filter(load => load.status === 'failed').length;
    // FR-024: 4 in-range loads with 1 failed -> 25%
    const failedPercentage = loadsRun === 0 ? 0 : Math.round((failedCount / loadsRun) * 100);

    const auditRecords = store.collection('audit').all();
    const traysReprocessed = auditRecords.filter(record => {
      if (record.entityType !== 'tray' || record.changes?.status?.to !== 'needs_reprocessing') return false;
      const at = (record.at || '').slice(0, 10);
      return at >= startDate && at <= endDate;
    }).length;

    // FR-024: expiring-soon is always relative to today, independent of the chosen range
    const today = new Date().toISOString().slice(0, 10);
    const horizon = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);
    const sterileTrays = store.collection('trays').all({ status: 'sterile' });
    const expiringSoonCount = sterileTrays.filter(tray => {
      if (!tray.sterileExpiryDate) return false;
      const expiry = tray.sterileExpiryDate.slice(0, 10);
      return expiry >= today && expiry <= horizon;
    }).length;

    return { loadsRun, failedPercentage, traysReprocessed, expiringSoonCount };
  });
}

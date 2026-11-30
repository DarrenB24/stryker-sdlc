// Supervisor and auditor read the immutable audit trail. No route here (or anywhere) edits or
// deletes an audit record — every record is written elsewhere, via lib/accounts.js's audit().
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.get('/api/audit', (req, res) => {
    // FR-026: only a signed-in supervisor or auditor may read the audit trail
    const user = sessionUser(store, req);
    if (!user || !['supervisor', 'auditor'].includes(user.role)) {
      // FR-025: a role-restriction refusal is itself recorded in the audit trail
      audit(store, { actorId: user?.id ?? null, entityType: 'audit', entityId: null, action: 'view_audit_denied', before: {}, after: {} });
      return res.error(403, 'Forbidden');
    }

    const { trayId, loadId, startDate, endDate } = req.query || {};

    // FR-026: the date range must be well-formed before any filter is applied
    if (startDate && endDate && endDate < startDate) {
      return res.error(400, 'End date must be on or after the start date');
    }

    let records = store.collection('audit').all();
    if (trayId) records = records.filter(record => record.entityId === trayId);
    if (loadId) records = records.filter(record => record.entityId === loadId);
    if (startDate) records = records.filter(record => record.at.slice(0, 10) >= startDate);
    if (endDate) records = records.filter(record => record.at.slice(0, 10) <= endDate);

    // FR-025: every record shows who, when, which record, and each field's old and new value
    res.json({
      records: records.map(record => ({
        id: record.id,
        timestamp: record.at,
        userId: record.actorId,
        entityType: record.entityType,
        entityId: record.entityId,
        fields: Object.entries(record.changes || {}).map(([fieldName, { from, to }]) => ({
          fieldName,
          oldValue: from,
          newValue: to,
        })),
      })),
    });
  });
}

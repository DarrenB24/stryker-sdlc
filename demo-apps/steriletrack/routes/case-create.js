// OR coordinator requests and edits a surgical case.
import { sessionUser, audit } from '../lib/accounts.js';
import { HttpError, requireFields } from '../lib/router.js';

export default function register(router, store) {
  router.post('/api/cases', (req, res) => {
    // FR-018/FR-006: only a signed-in OR coordinator may create a case; refusals are audited
    const user = sessionUser(store, req);
    if (!user || user.role !== 'or_coordinator') {
      audit(store, { actorId: user?.id ?? null, entityType: 'case', entityId: null, action: 'create_case_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    // FR-018: case number, date/time and operating room are required
    requireFields(req.body, ['caseNumber', 'dateTime', 'operatingRoom']);

    // FR-018: case numbers must be unique (DEC-013)
    if (store.collection('cases').all({ caseNumber: req.body.caseNumber }).length > 0) {
      throw new HttpError(400, 'case number already in use');
    }

    const { caseNumber, dateTime, operatingRoom } = req.body;
    const record = store.collection('cases').insert({ caseNumber, dateTime, operatingRoom, requestedBy: user.id });

    // FR-018: requested trays are recorded informationally only (DEC-009 free choice, no match required)
    const trayIds = Array.isArray(req.body.trayIds) ? req.body.trayIds : [];
    const requestedTrayIds = trayIds.map(trayId => store.collection('caseRequestedTrays').insert({ caseId: record.id, trayId }).trayId);

    audit(store, { actorId: user.id, entityType: 'case', entityId: record.id, action: 'create', before: {}, after: record });

    res.status(201).json({ case: record, requestedTrayIds });
  });

  router.put('/api/cases/:id', (req, res) => {
    // FR-018/FR-006: only a signed-in OR coordinator may edit a case; refusals are audited
    const user = sessionUser(store, req);
    if (!user || user.role !== 'or_coordinator') {
      audit(store, { actorId: user?.id ?? null, entityType: 'case', entityId: req.params.id, action: 'update_case_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const existing = store.collection('cases').get(req.params.id);
    if (!existing) throw new HttpError(404, 'case not found');

    // FR-018: a case is locked once any tray has been issued to it
    if (store.collection('issuances').all({ caseId: req.params.id }).length > 0) {
      throw new HttpError(400, 'this case is locked because a tray has already been issued to it');
    }

    const patch = {};
    for (const key of ['caseNumber', 'dateTime', 'operatingRoom']) {
      if (req.body[key] !== undefined) patch[key] = req.body[key];
    }
    const updated = store.collection('cases').update(req.params.id, patch);

    if (Array.isArray(req.body.trayIds)) {
      for (const row of store.collection('caseRequestedTrays').all({ caseId: req.params.id })) {
        store.collection('caseRequestedTrays').remove(row.id);
      }
      for (const trayId of req.body.trayIds) store.collection('caseRequestedTrays').insert({ caseId: req.params.id, trayId });
    } else if (req.body.trayIds !== undefined) {
      for (const row of store.collection('caseRequestedTrays').all({ caseId: req.params.id })) {
        store.collection('caseRequestedTrays').remove(row.id);
      }
    }

    audit(store, { actorId: user.id, entityType: 'case', entityId: existing.id, action: 'update', before: existing, after: updated });

    res.json({ case: updated });
  });

  router.get('/api/cases', (req, res) => {
    const user = sessionUser(store, req);
    // FR-006: refusals are audited
    if (!user) {
      audit(store, { actorId: null, entityType: 'case', entityId: null, action: 'list_cases_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const cases = store.collection('cases').all().map(c => ({
      id: c.id,
      caseNumber: c.caseNumber,
      dateTime: c.dateTime,
      operatingRoom: c.operatingRoom,
      requestedTrayCount: store.collection('caseRequestedTrays').all({ caseId: c.id }).length,
      locked: store.collection('issuances').all({ caseId: c.id }).length > 0,
    }));

    res.json({ cases });
  });
}

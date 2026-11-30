// FR-021: a supervisor recalls a load, quarantining its Sterile trays. FR-022: supervisors and
// auditors view the resulting recall record.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

function recallData(store, loadId) {
  const loadTrayRows = store.collection('loadTrays').all({ loadId });
  const trays = loadTrayRows.map(row => store.collection('trays').get(row.trayId)).filter(Boolean);

  const cases = [];
  const seenCaseIds = new Set();
  for (const tray of trays) {
    for (const issuance of store.collection('issuances').all({ trayId: tray.id })) {
      if (seenCaseIds.has(issuance.caseId)) continue;
      seenCaseIds.add(issuance.caseId);
      const caseRecord = store.collection('cases').get(issuance.caseId);
      if (caseRecord) cases.push(caseRecord);
    }
  }

  const quarantinedTrays = trays.filter(tray => tray.status === 'quarantined');

  return { cases, quarantinedTrays };
}

export default function register(router, store) {
  const loads = store.collection('loads');
  const trays = store.collection('trays');
  const recalls = store.collection('recalls');

  router.post('/api/loads/:id/recall', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-021/FR-006: only a signed-in supervisor may recall a load; refusals are audited.
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'load', entityId: req.params.id, action: 'recall_load_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const load = loads.get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');

    // FR-021: a load may be recalled regardless of its status (Open, Released or Failed).
    for (const row of store.collection('loadTrays').all({ loadId: load.id })) {
      const tray = trays.get(row.trayId);
      if (tray && tray.status === 'sterile') {
        trays.update(tray.id, { status: 'quarantined' });
        audit(store, {
          actorId: actor.id,
          entityType: 'tray',
          entityId: tray.id,
          action: 'quarantine',
          before: { status: 'sterile' },
          after: { status: 'quarantined' },
        });
      }
    }

    const recall = recalls.insert({ loadId: load.id, initiatedBy: actor.id, initiatedAt: new Date().toISOString() });
    audit(store, { actorId: actor.id, entityType: 'recall', entityId: recall.id, action: 'recall', before: null, after: recall });

    const { cases, quarantinedTrays } = recallData(store, load.id);

    res.status(201);
    return { recall, cases, quarantinedTrays };
  });

  router.get('/api/loads/:id/recall', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-022/FR-006: only a signed-in supervisor or auditor may view a recall record; refusals are audited.
    if (!actor || !['supervisor', 'auditor'].includes(actor.role)) {
      audit(store, { actorId: actor?.id ?? null, entityType: 'load', entityId: req.params.id, action: 'view_recall_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const matches = recalls.all({ loadId: req.params.id });
    const recall = matches[matches.length - 1];
    if (!recall) throw new HttpError(404, 'Load has not been recalled');

    const { cases, quarantinedTrays } = recallData(store, req.params.id);
    return { recall, cases, quarantinedTrays };
  });
}

// Technician issues a tray to a case and returns it after surgery.
import { sessionUser, audit } from '../lib/accounts.js';
import { HttpError, requireFields } from '../lib/router.js';

// Mirrors routes/tray-search.js's rule exactly (FR-017): a stored 'sterile' tray whose expiry has
// passed always displays as 'expired'.
function effectiveStatus(tray) {
  if (tray.status === 'sterile' && tray.sterileExpiryDate && new Date(tray.sterileExpiryDate).getTime() <= Date.now()) {
    return 'expired';
  }
  return tray.status;
}

export default function register(router, store) {
  router.post('/api/cases/:id/issue', (req, res) => {
    // FR-019: only a signed-in technician may issue a tray
    const user = sessionUser(store, req);
    if (!user || user.role !== 'technician') {
      // FR-025: a role-restriction refusal is itself recorded in the audit trail
      audit(store, { actorId: user?.id ?? null, entityType: 'case', entityId: req.params.id, action: 'issue_tray_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const theCase = store.collection('cases').get(req.params.id);
    if (!theCase) throw new HttpError(404, 'case not found');

    requireFields(req.body, ['trayId']);

    const tray = store.collection('trays').get(req.body.trayId);
    if (!tray) throw new HttpError(404, 'tray not found');

    // FR-019: one case at a time — refuse if the tray has an open issuance for any case.
    // Checked before the sterile-status check: issuing always flips a tray's status away
    // from 'sterile', so a tray with an open issuance is never still 'sterile' — the
    // sterile check would otherwise mask this rule for every real re-issue attempt.
    if (store.collection('issuances').all({ trayId: tray.id, returnedAt: null }).length > 0) {
      throw new HttpError(400, 'tray is already issued to another case');
    }

    // FR-017/FR-019: tray must be Sterile and unexpired (this also refuses an Expired tray)
    if (effectiveStatus(tray) !== 'sterile') throw new HttpError(400, 'tray must be Sterile and unexpired to be issued');

    // FR-019: no check against caseRequestedTrays — any tray qualifies (DEC-009)
    const issuedAt = new Date().toISOString();
    const issuance = store.collection('issuances').insert({
      caseId: theCase.id,
      trayId: tray.id,
      issuedBy: user.id,
      issuedAt,
      returnedBy: null,
      returnedAt: null,
    });

    const updatedTray = store.collection('trays').update(tray.id, { status: 'issued', currentCaseId: theCase.id });

    audit(store, { actorId: user.id, entityType: 'tray', entityId: tray.id, action: 'update', before: tray, after: updatedTray });

    res.status(201);
    return { issuance, tray: updatedTray };
  });

  router.post('/api/trays/:id/return', (req, res) => {
    // FR-020: only a signed-in technician may return a tray
    const user = sessionUser(store, req);
    if (!user || user.role !== 'technician') {
      // FR-025: a role-restriction refusal is itself recorded in the audit trail
      audit(store, { actorId: user?.id ?? null, entityType: 'tray', entityId: req.params.id, action: 'return_tray_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const tray = store.collection('trays').get(req.params.id);
    if (!tray) throw new HttpError(404, 'tray not found');

    if (tray.status !== 'issued') throw new HttpError(400, 'tray must be Issued to be returned');

    const openIssuance = store.collection('issuances').all({ trayId: tray.id, returnedAt: null })[0];
    if (!openIssuance) throw new HttpError(404, 'issuance not found');

    const returnedAt = new Date().toISOString();
    const updatedIssuance = store.collection('issuances').update(openIssuance.id, { returnedBy: user.id, returnedAt });

    const updatedTray = store.collection('trays').update(tray.id, { status: 'decontamination', currentCaseId: null });

    audit(store, { actorId: user.id, entityType: 'tray', entityId: tray.id, action: 'update', before: tray, after: updatedTray });

    res.status(200);
    return { tray: updatedTray, issuance: updatedIssuance };
  });

  router.get('/api/cases/:id/issuances', (req, res) => {
    const user = sessionUser(store, req);
    if (!user) {
      // FR-025: a role-restriction refusal is itself recorded in the audit trail
      audit(store, { actorId: null, entityType: 'case', entityId: req.params.id, action: 'list_issuances_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const theCase = store.collection('cases').get(req.params.id);
    if (!theCase) throw new HttpError(404, 'case not found');

    return {
      issuances: store.collection('issuances').all({ caseId: req.params.id }).map(i => ({
        ...i,
        trayCode: store.collection('trays').get(i.trayId)?.code ?? null,
      })),
    };
  });
}

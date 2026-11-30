// FR-016: a technician records a sterilizer load's cycle results.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

const PASS_FAIL = ['pass', 'fail'];
const BI_VALUES = ['pass', 'fail', 'pending'];

export default function register(router, store) {
  router.post('/api/loads/:id/results', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-016/FR-006: only a signed-in technician may record results; refusals are audited.
    if (!actor || actor.role !== 'technician') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'load', entityId: req.params.id, action: 'record_results_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const load = store.collection('loads').get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');
    // FR-016: a load that is not Open is refused, naming the load's status.
    if (load.status !== 'open') throw new HttpError(400, 'load must be Open to record results');

    const physicalSupplied = req.body.physicalResult !== undefined;
    const chemicalSupplied = req.body.chemicalResult !== undefined;
    const biSupplied = req.body.biResult !== undefined;

    if (physicalSupplied && !PASS_FAIL.includes(req.body.physicalResult)) throw new HttpError(400, 'physicalResult must be pass or fail');
    if (chemicalSupplied && !PASS_FAIL.includes(req.body.chemicalResult)) throw new HttpError(400, 'chemicalResult must be pass or fail');

    if (load.biRequired === true) {
      if (biSupplied && !BI_VALUES.includes(req.body.biResult)) throw new HttpError(400, 'biological indicator result must be pass, fail or pending');
    } else if (load.biRequired === false && biSupplied) {
      // FR-016: a load not requiring a biological indicator does not accept one.
      throw new HttpError(400, 'biological indicator result is not applicable to this load');
    } else if (biSupplied && !BI_VALUES.includes(req.body.biResult)) {
      throw new HttpError(400, 'biological indicator result must be pass, fail or pending');
    }

    // FR-016: any failing value supplied now immediately fails the load, so a not-yet-entered field is not required.
    const immediateFail = (physicalSupplied && req.body.physicalResult === 'fail')
      || (chemicalSupplied && req.body.chemicalResult === 'fail')
      || (biSupplied && req.body.biResult === 'fail');

    if (!immediateFail) {
      const missing = [];
      if (!physicalSupplied && load.physicalResult == null) missing.push('physicalResult');
      if (!chemicalSupplied && load.chemicalResult == null) missing.push('chemicalResult');
      if (missing.length) throw new HttpError(400, `Missing required field${missing.length > 1 ? 's' : ''}: ${missing.join(', ')}`);

      // FR-016: a steam load with implants requires a biological indicator result, unless already recorded.
      if (load.biRequired === true && !biSupplied && load.biResult == null) {
        throw new HttpError(400, 'biological indicator result must be pass, fail or pending');
      }
    }

    const physicalResult = physicalSupplied ? req.body.physicalResult : load.physicalResult;
    const chemicalResult = chemicalSupplied ? req.body.chemicalResult : load.chemicalResult;
    const biResult = biSupplied ? req.body.biResult : load.biResult;

    const before = { physicalResult: load.physicalResult, chemicalResult: load.chemicalResult, biResult: load.biResult };
    const after = { physicalResult, chemicalResult, biResult };

    let updated = store.collection('loads').update(load.id, { physicalResult, chemicalResult, biResult });
    audit(store, { actorId: actor.id, entityType: 'load', entityId: load.id, action: 'record_results', before, after });

    // FR-016: any failing required result immediately fails the load, even if others are not yet entered.
    const failed = physicalResult === 'fail' || chemicalResult === 'fail' || biResult === 'fail';
    if (failed) {
      updated = store.collection('loads').update(load.id, { status: 'failed', failedAt: new Date().toISOString() });
      // FR-016: every tray currently in a Failed load becomes Needs reprocessing.
      for (const tray of store.collection('trays').all({ currentLoadId: load.id })) {
        // FR-016: canonical Needs reprocessing status matches routes/tray-assembly.js HELD_STATUSES.
        const trayBefore = { status: tray.status };
        const trayAfter = { status: 'needsReprocessing' };
        store.collection('trays').update(tray.id, trayAfter);
        // FR-016: audit() only persists the computed `changes` diff; also keep the raw
        // before/after on the record so the full old/new status is visible (see routes/tray-detail.js).
        const trayAuditEntry = audit(store, { actorId: actor.id, entityType: 'tray', entityId: tray.id, action: 'load_failed', before: trayBefore, after: trayAfter });
        store.collection('audit').update(trayAuditEntry.id, { before: trayBefore, after: trayAfter });
      }
    }

    res.status(200);
    return { load: updated };
  });
}

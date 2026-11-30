// FR-015: a technician creates a sterilizer load.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

const CYCLE_TYPES = ['steam', 'low_temperature'];

export default function register(router, store) {
  const loads = store.collection('loads');

  router.post('/api/loads', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-015/FR-006: only a signed-in technician may create a load (no session is folded into this 403); refusals are audited.
    if (!actor || actor.role !== 'technician') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'load', entityId: null, action: 'create_load_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }
    requireFields(req.body, ['number', 'sterilizerId', 'cycleType']);
    const { number, sterilizerId, cycleType } = req.body;
    // FR-015: the load number must be unique across all loads.
    if (loads.all({ number }).length > 0) throw new HttpError(400, 'load number already in use');
    // FR-015: cycle type must be steam or low_temperature.
    if (!CYCLE_TYPES.includes(cycleType)) throw new HttpError(400, 'cycle type must be steam or low_temperature');
    const load = loads.insert({
      number,
      sterilizerId,
      cycleType,
      status: 'open',
      physicalResult: null,
      chemicalResult: null,
      biRequired: false,
      biResult: null,
      createdBy: actor.id,
      releasedBy: null,
      releasedAt: null,
      failedAt: null,
    });
    res.status(201);
    return { load };
  });

  router.get('/api/loads', (req, res) => {
    const actor = sessionUser(store, req);
    if (!actor) throw new HttpError(401, 'Sign in required');
    const all = loads.all().reverse();
    return {
      loads: all.map(({ id, number, sterilizerId, cycleType, status, createdBy, biRequired, biResult, physicalResult, chemicalResult }) =>
        ({ id, number, sterilizerId, cycleType, status, createdBy, biRequired, biResult, physicalResult, chemicalResult })),
    };
  });
}

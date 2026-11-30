// FR-015: a technician adds an Assembled tray to an open load. FR-013: a Needs repair tray is refused.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  const loads = store.collection('loads');
  const trays = store.collection('trays');
  const loadTrays = store.collection('loadTrays');

  router.post('/api/loads/:id/trays', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-015/FR-006: only a signed-in technician may add a tray to a load; refusals are audited
    if (!actor || actor.role !== 'technician') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'load', entityId: req.params.id, action: 'add_tray_to_load_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const load = loads.get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');
    if (load.status !== 'open') throw new HttpError(400, 'load must be open to add trays');

    requireFields(req.body, ['trayId']);

    let tray = trays.get(req.body.trayId);
    if (!tray) tray = trays.all({ code: req.body.trayId })[0];
    if (!tray) throw new HttpError(404, 'tray not found');

    // FR-015: a tray already in another open (not yet released or failed) load cannot be added again.
    // Checked before the Assembled status check: adding a tray sets its status to in_load, so this
    // must run first or the one-open-load rule can never be the reason given for a second add attempt.
    for (const row of loadTrays.all({ trayId: tray.id })) {
      const otherLoad = loads.get(row.loadId);
      if (otherLoad && otherLoad.status === 'open') throw new HttpError(400, 'tray is already in an open load');
    }

    // FR-013: a tray that is not Assembled (including Needs repair) cannot be added to a load.
    if (tray.status !== 'assembled') throw new HttpError(400, 'tray must be Assembled to add it to a load');
    // FR-015: the tray's method must match the load's cycle type.
    if (tray.method !== load.cycleType) throw new HttpError(400, "tray method must match the load's cycle type");

    // FR-015: a load holds at most 12 trays.
    if (loadTrays.all({ loadId: load.id }).length >= 12) throw new HttpError(400, 'a load holds at most 12 trays');

    loadTrays.insert({ loadId: load.id, trayId: tray.id, addedAt: new Date().toISOString() });
    const updatedTray = trays.update(tray.id, { status: 'in_load', currentLoadId: load.id });
    let updatedLoad = load;
    if (load.cycleType === 'steam' && tray.hasImplants) {
      updatedLoad = loads.update(load.id, { biRequired: true });
    }
    audit(store, {
      actorId: actor.id,
      entityType: 'tray',
      entityId: tray.id,
      action: 'add_to_load',
      before: { status: 'assembled' },
      after: { status: 'in_load' },
    });

    res.status(200);
    return { load: updatedLoad, tray: updatedTray };
  });

  router.get('/api/loads/:id/trays', (req, res) => {
    const actor = sessionUser(store, req);
    if (!actor) throw new HttpError(401, 'Sign in required');
    const load = loads.get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');
    const rows = loadTrays.all({ loadId: load.id });
    return { trays: rows.map(row => ({ ...trays.get(row.trayId), addedAt: row.addedAt })) };
  });
}

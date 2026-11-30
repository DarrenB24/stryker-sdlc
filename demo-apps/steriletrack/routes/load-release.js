// FR-017: a user other than the creator releases a qualifying load; its trays become Sterile.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  const loads = store.collection('loads');
  const trays = store.collection('trays');

  router.post('/api/loads/:id/release', (req, res) => {
    const actor = sessionUser(store, req);
    if (!actor) throw new HttpError(401, 'Sign in required');

    const load = loads.get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');

    // FR-017: the releaser must not be the load's creator, regardless of role.
    if (actor.id === load.createdBy) throw new HttpError(400, 'the user who releases a load must not be the one who created it');

    // FR-017: physical, chemical and (when required) biological results must all be pass, checked in this order.
    if (load.physicalResult !== 'pass') throw new HttpError(400, 'load cannot be released: physical result is missing or not passing');
    if (load.chemicalResult !== 'pass') throw new HttpError(400, 'load cannot be released: chemical result is missing or not passing');
    if (load.biRequired && load.biResult !== 'pass') throw new HttpError(400, 'load cannot be released: biological indicator result is missing or not passing');

    const releasedAt = new Date().toISOString();
    const updatedLoad = loads.update(load.id, { status: 'released', releasedBy: actor.id, releasedAt });
    audit(store, {
      actorId: actor.id,
      entityType: 'load',
      entityId: load.id,
      action: 'release',
      before: { status: 'open' },
      after: { status: 'released' },
    });

    // FR-017: every tray in the load becomes Sterile, with an expiry set from the release time and its wrapping.
    const updatedTrays = [];
    for (const tray of trays.all({ currentLoadId: load.id })) {
      const days = tray.wrapping === 'wrap' ? 30 : 180;
      const sterileExpiryDate = new Date(new Date(releasedAt).getTime() + days * 86400000).toISOString();
      const updatedTray = trays.update(tray.id, { status: 'sterile', sterileExpiryDate, currentLoadId: null });
      audit(store, {
        actorId: actor.id,
        entityType: 'tray',
        entityId: tray.id,
        action: 'sterilize',
        before: { status: tray.status, sterileExpiryDate: tray.sterileExpiryDate },
        after: { status: 'sterile', sterileExpiryDate },
      });
      updatedTrays.push(updatedTray);
    }

    res.status(200);
    return { load: updatedLoad, trays: updatedTrays };
  });

  // FR-017: lets the UI disable the Release button for the load's creator before they try to release it.
  router.get('/api/loads/:id/release', (req, res) => {
    const actor = sessionUser(store, req);
    if (!actor) throw new HttpError(401, 'Sign in required');

    const load = loads.get(req.params.id);
    if (!load) throw new HttpError(404, 'load not found');

    return { canRelease: actor.id !== load.createdBy };
  });
}

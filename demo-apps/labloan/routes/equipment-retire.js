// Equipment catalog: retire an item (lab manager only), guarded against unended bookings.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.post('/api/equipment/:id/retire', (req) => {
    // FR-009: only a signed-in lab manager may retire an item.
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Not signed in');
    // FR-005: a refused out-of-role request must leave an audit record of the attempt.
    if (user.role !== 'lab_manager') {
      audit(store, { actorId: user.id, entityType: 'user', entityId: user.id, action: 'access-denied', before: {}, after: { path: req.path, method: req.method } });
      throw new HttpError(403, 'Forbidden');
    }

    const item = store.collection('equipment').get(req.params.id);
    if (!item) throw new HttpError(404, 'Equipment not found');

    // FR-009: an active booking that has not yet ended blocks retirement; open tickets do not.
    const blocking = store.collection('bookings')
      .all({ itemId: item.id, status: 'active' })
      .some(b => new Date(b.endTime) > new Date());
    if (blocking) throw new HttpError(400, 'Item has a booking that has not yet ended');

    const oldStatus = item.status;
    const updated = store.collection('equipment').update(item.id, { status: 'retired' });
    const entry = audit(store, {
      actorId: user.id,
      entityType: 'Equipment',
      entityId: item.id,
      action: 'retire',
      before: { status: oldStatus },
      after: { status: 'retired' },
    });
    // FR-009: the audit entry records the changed field alongside the shared helper's before/after changes.
    store.collection('audit').update(entry.id, { field: 'status', oldValue: oldStatus, newValue: 'retired' });
    return updated;
  });
}

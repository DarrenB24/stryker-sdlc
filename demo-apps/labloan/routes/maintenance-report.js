// FR-019: any signed-in user, including an auditor, reports a fault on an item.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

// routes/auth.js does not exist yet in this worktree, so the sign-in guard is defined locally,
// matching the precedent in routes/equipment-search.js.
function requireUser(store, req) {
  const user = sessionUser(store, req);
  if (!user) throw new HttpError(401, 'Sign in required');
  return user;
}

export default function register(router, store) {
  router.post('/api/tickets', (req) => {
    const user = requireUser(store, req);
    requireFields(req.body, ['itemId']);

    const item = store.collection('equipment').get(req.body.itemId);
    if (!item) throw new HttpError(404, 'Equipment not found');

    const ticket = store.collection('tickets').insert({
      itemId: item.id,
      reportedBy: user.id,
      status: 'open',
      description: req.body.description || '',
    });

    audit(store, {
      actorId: user.id,
      entityType: 'tickets',
      entityId: ticket.id,
      action: 'create',
      before: {},
      after: { itemId: ticket.itemId, status: 'open', description: ticket.description },
    });

    // FR-019: the item becomes out of service immediately; a ticket on an already out-of-service
    // item still opens, but no second status-change audit entry is written since nothing changed.
    if (item.status !== 'out_of_service') {
      store.collection('equipment').update(item.id, { status: 'out_of_service' });
      const entry = audit(store, {
        actorId: user.id,
        entityType: 'Equipment',
        entityId: item.id,
        action: 'status-change',
        before: { status: item.status },
        after: { status: 'out_of_service' },
      });
      store.collection('audit').update(entry.id, { field: 'status', oldValue: item.status, newValue: 'out_of_service' });
    }

    return ticket;
  });
}

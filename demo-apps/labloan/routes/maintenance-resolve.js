// FR-020: technician works a maintenance ticket to resolution (open -> in_progress -> resolved).
//   PATCH /api/tickets/:id          {newStatus}  (canonical, UR-011)
//   PATCH /api/tickets/:id/status   {newStatus}  (legacy alias)
//   GET  /api/tickets?itemId=       every ticket for an item, with reportedByEmail
import { HttpError, requireFields } from '../lib/router.js';
import { audit } from '../lib/accounts.js';
import { requireUser, requireRole } from './auth.js';

// FR-020/UR-011: shared handler backing both PATCH /api/tickets/:id (canonical) and the
// legacy PATCH /api/tickets/:id/status route so the two stay identical in behaviour.
function handleStatusUpdate(req, store) {
  // FR-020/UR-011: only a technician may advance a ticket's status; use the shared
  // requireRole so the 403 message and the access-denied audit entry (entityType:'user')
  // match every other role-gated endpoint in the app.
  const user = requireRole(req, store, ['technician']);

  // FR-020: tickets are shared with routes/maintenance-report.js's 'tickets' collection.
  const ticket = store.collection('tickets').get(req.params.id);
  if (!ticket) throw new HttpError(404, 'Ticket not found');

  requireFields(req.body, ['newStatus']);

  const transition = `${ticket.status}->${req.body.newStatus}`;

  if (transition === 'open->in_progress') {
    const updatedTicket = store.collection('tickets').update(ticket.id, { status: 'in_progress' });
    const before = { status: 'open' };
    const after = { status: 'in_progress' };
    const entry = audit(store, {
      actorId: user.id,
      entityType: 'MaintenanceTicket',
      entityId: ticket.id,
      action: 'start-work',
      before,
      after,
    });
    // UR-011: attach before/after directly (audit() itself only stores a computed diff).
    store.collection('audit').update(entry.id, { before, after });
    const item = store.collection('equipment').get(ticket.itemId);
    return { ticket: updatedTicket, item };
  }

  if (transition === 'in_progress->resolved') {
    const updatedTicket = store.collection('tickets').update(ticket.id, { status: 'resolved' });
    const ticketBefore = { status: 'in_progress' };
    const ticketAfter = { status: 'resolved' };
    const ticketEntry = audit(store, {
      actorId: user.id,
      entityType: 'MaintenanceTicket',
      entityId: ticket.id,
      action: 'resolve',
      before: ticketBefore,
      after: ticketAfter,
    });
    store.collection('audit').update(ticketEntry.id, { before: ticketBefore, after: ticketAfter });

    // FR-020: the item returns to Available only if its calibration is not overdue; otherwise it stays Out of service.
    let item = store.collection('equipment').get(ticket.itemId);
    const overdue = Boolean(item?.calibrationDueDate) && new Date(item.calibrationDueDate).getTime() < Date.now();
    if (item && !overdue && item.status !== 'available') {
      const previousItemStatus = item.status;
      item = store.collection('equipment').update(item.id, { status: 'available' });
      const itemBefore = { status: previousItemStatus };
      const itemAfter = { status: 'available' };
      const itemEntry = audit(store, {
        actorId: user.id,
        entityType: 'Equipment',
        entityId: item.id,
        action: 'ticket-resolved',
        before: itemBefore,
        after: itemAfter,
      });
      store.collection('audit').update(itemEntry.id, { before: itemBefore, after: itemAfter });
    }

    return { ticket: updatedTicket, item };
  }

  // FR-020: any other transition (open->resolved, resolved->anything, repeating the same status) is refused.
  throw new HttpError(400, 'A ticket must move Open to In progress to Resolved in order');
}

export default function register(router, store) {
  // UR-011: both routes must share the exact same handler function object so the
  // route table's canonical and legacy-alias entries are reference-equal.
  const handler = (req) => handleStatusUpdate(req, store);

  // UR-011/NFR-008: canonical resource-identified update path.
  router.patch('/api/tickets/:id', handler);

  // Kept for back-compat with existing callers/tests.
  router.patch('/api/tickets/:id/status', handler);

  router.get('/api/tickets', (req) => {
    requireUser(req, store);
    requireFields(req.query, ['itemId']);
    const tickets = store.collection('tickets').all({ itemId: req.query.itemId });
    return tickets.map(ticket => ({
      ...ticket,
      reportedByEmail: store.collection('users').get(ticket.reportedBy)?.email || '',
    }));
  });
}

// TASK-010: lab manager cancels any booking with a reason.
//   POST /api/bookings/:id/manager-cancel  { reason }
import { HttpError, requireFields } from '../lib/router.js';
import { requireRole } from './auth.js';
import { audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.post('/api/bookings/:id/manager-cancel', (req, res) => {
    // FR-013: only a lab manager may cancel another user's booking.
    const user = requireRole(req, store, ['lab_manager']);
    // FR-013: a reason is required to cancel.
    requireFields(req.body, ['reason']);

    const booking = store.collection('bookings').get(req.params.id);
    if (!booking) throw new HttpError(404, 'Booking not found');

    // FR-013: this only changes the Booking record, never Equipment's status or check-out link,
    // regardless of whether the booking's item is currently in use.
    const updated = store.collection('bookings').update(booking.id, {
      status: 'cancelled',
      cancelledBy: user.id,
      cancelReason: req.body.reason,
    });

    audit(store, { actorId: user.id, entityType: 'booking', entityId: booking.id, action: 'cancel', before: booking, after: updated });

    res.json(updated);
  });
}

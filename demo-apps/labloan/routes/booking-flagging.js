// Shared (non-HTTP) implementation of UR-010's booking-flag set/clear rule, so the calibration-record
// task (TASK-013) can call updateBookingFlagsForItem after saving a result instead of reimplementing it.
import { audit } from '../lib/accounts.js';

// No routes: this module exposes no HTTP endpoints, only the register() the routes/ auto-loader requires.
export default function register(router, store) {}

// FR-018: flag active bookings no longer covered by the item's due date, and clear ones that are covered again.
// FR-023: forward actorId into the audit entry so this change is recorded the same way as other changes.
export function updateBookingFlagsForItem(store, itemId, newDueDate, actorId = null) {
  const bookings = store.collection('bookings');
  const due = new Date(newDueDate).getTime();
  for (const booking of bookings.all({ itemId, status: 'active' })) {
    const covered = new Date(booking.endTime).getTime() <= due;
    if (!covered && !booking.flagged) {
      const before = { flagged: booking.flagged, flagReason: booking.flagReason };
      const after = { flagged: true, flagReason: "This item's calibration due date no longer covers this booking" };
      bookings.update(booking.id, after);
      audit(store, { actorId, entityType: 'Booking', entityId: booking.id, action: 'update', before, after });
    } else if (covered && booking.flagged === true) {
      const before = { flagged: booking.flagged, flagReason: booking.flagReason };
      const after = { flagged: false, flagReason: '' };
      bookings.update(booking.id, after);
      audit(store, { actorId, entityType: 'Booking', entityId: booking.id, action: 'update', before, after });
    }
  }
}

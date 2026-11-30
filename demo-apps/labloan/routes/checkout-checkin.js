// Check-out and check-in: technician-only transitions between a Booking and its Equipment.
import { HttpError } from '../lib/router.js';
import { requireRole } from '../routes/auth.js';
import { audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.post('/api/bookings/:id/checkout', async (req) => {
    const user = await requireRole(req, store, ['technician']);

    const booking = store.collection('bookings').get(req.params.id);
    if (!booking) throw new HttpError(404, 'Booking not found');

    // FR-016: only an active booking may be checked out.
    if (booking.status !== 'active') throw new HttpError(400, 'Booking is not active');

    // FR-016: checkout is only allowed inside the booking's own time window.
    const now = Date.now();
    if (now < new Date(booking.startTime).getTime() || now > new Date(booking.endTime).getTime()) {
      throw new HttpError(400, "Checkout is only allowed during the booking's time window");
    }

    const item = store.collection('equipment').get(booking.itemId);
    if (!item) throw new HttpError(404, 'Equipment not found');

    // FR-016: an item whose calibration is overdue cannot be checked out.
    if (item.calibrationDueDate && new Date(item.calibrationDueDate).getTime() < now) {
      throw new HttpError(400, "Item's calibration is overdue");
    }

    const updated = store.collection('equipment').update(item.id, {
      status: 'in_use',
      checkedOutBookingId: booking.id,
    });
    audit(store, {
      actorId: user.id,
      entityType: 'Equipment',
      entityId: item.id,
      action: 'checkout',
      before: { status: item.status, checkedOutBookingId: item.checkedOutBookingId ?? null },
      after: { status: 'in_use', checkedOutBookingId: booking.id },
    });
    return updated;
  });

  router.post('/api/bookings/:id/checkin', async (req) => {
    const user = await requireRole(req, store, ['technician']);

    const booking = store.collection('bookings').get(req.params.id);
    if (!booking) throw new HttpError(404, 'Booking not found');

    // FR-017: condition must be exactly 'OK' or 'Damaged'.
    if (!['OK', 'Damaged'].includes(req.body?.condition)) {
      throw new HttpError(400, "condition must be 'OK' or 'Damaged'");
    }

    const item = store.collection('equipment').get(booking.itemId);
    if (!item) throw new HttpError(404, 'Equipment not found');

    // FR-017: only an item currently In use may be checked in.
    if (item.status !== 'in_use') throw new HttpError(400, 'Item is not currently In use');

    const condition = req.body.condition;

    if (condition === 'OK') {
      const updated = store.collection('equipment').update(item.id, {
        status: 'available',
        checkedOutBookingId: null,
      });
      audit(store, {
        actorId: user.id,
        entityType: 'Equipment',
        entityId: item.id,
        action: 'checkin',
        before: { status: 'in_use', checkedOutBookingId: item.checkedOutBookingId ?? null },
        after: { status: 'available', checkedOutBookingId: null },
      });
      return updated;
    }

    // condition === 'Damaged'
    const updated = store.collection('equipment').update(item.id, {
      status: 'out_of_service',
      checkedOutBookingId: null,
    });
    audit(store, {
      actorId: user.id,
      entityType: 'Equipment',
      entityId: item.id,
      action: 'checkin',
      before: { status: 'in_use', checkedOutBookingId: item.checkedOutBookingId ?? null },
      after: { status: 'out_of_service', checkedOutBookingId: null },
    });
    const ticket = store.collection('maintenanceTickets').insert({
      itemId: item.id,
      status: 'open',
      reportedBy: user.id,
      description: '',
    });
    audit(store, {
      actorId: user.id,
      entityType: 'MaintenanceTicket',
      entityId: ticket.id,
      action: 'create',
      before: {},
      after: { itemId: item.id, status: 'open', reportedBy: user.id, description: '' },
    });
    return { ...updated, maintenanceTicketId: ticket.id };
  });
}

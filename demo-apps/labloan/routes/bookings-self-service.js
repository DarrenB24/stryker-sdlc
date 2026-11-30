// Self-service booking actions for the signed-in user: cancel a booking, list "my bookings",
// and look up an item's bookings for a chosen day.
import { requireUser } from '../routes/auth.js';
import { audit } from '../lib/accounts.js';
import { HttpError } from '../lib/router.js';

export const SITE_TIMEZONE = process.env.LABLOAN_TIMEZONE || 'America/Detroit';

// NFR-005: booking times are stored in UTC and shown in the site's configured time zone.
export function formatInTimeZone(iso, timeZone = SITE_TIMEZONE) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(new Date(iso))
      .map(part => [part.type, part.value])
  );
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

export default function register(router, store) {
  // FR-012: a researcher may cancel their own booking before it has started.
  router.post('/api/bookings/:id/cancel', (req, res) => {
    const caller = requireUser(req, store);
    const booking = store.collection('bookings').get(req.params.id);
    if (!booking) throw new HttpError(404, 'Booking not found');
    if (booking.userId !== caller.id) throw new HttpError(403, 'You may only cancel your own bookings');
    if (Date.now() >= new Date(booking.startTime).getTime()) throw new HttpError(400, 'Booking has already started');
    const updated = store.collection('bookings').update(booking.id, { status: 'cancelled', cancelledBy: caller.id });
    audit(store, { actorId: caller.id, entityType: 'booking', entityId: booking.id, action: 'cancel', before: booking, after: updated });
    return res.json(updated);
  });

  // FR-014: a signed-in user sees their own upcoming and past bookings.
  router.get('/api/bookings/mine', (req, res) => {
    const caller = requireUser(req, store);
    const mine = store.collection('bookings').all({ userId: caller.id });
    const now = Date.now();

    const present = booking => {
      const item = store.collection('equipment').get(booking.itemId);
      return {
        id: booking.id,
        itemId: booking.itemId,
        itemName: item?.name || '',
        assetTag: item?.assetTag || '',
        startTime: booking.startTime,
        endTime: booking.endTime,
        startDisplay: formatInTimeZone(booking.startTime),
        endDisplay: formatInTimeZone(booking.endTime),
        status: booking.status,
        flagged: Boolean(booking.flagged),
        flagReason: booking.flagReason,
        cancelledBy: booking.cancelledBy,
        // FR-013: the manager's cancellation reason must be visible to the booker.
        cancelReason: booking.cancelReason,
      };
    };

    const upcoming = mine
      .filter(b => b.status === 'active' && new Date(b.endTime).getTime() > now)
      .sort((a, b) => new Date(a.startTime).getTime() - new Date(b.startTime).getTime())
      .map(present);

    const past = mine
      .filter(b => b.status === 'cancelled' || new Date(b.endTime).getTime() <= now)
      .sort((a, b) => new Date(b.startTime).getTime() - new Date(a.startTime).getTime())
      .map(present);

    return res.json({ upcoming, past });
  });

  // FR-014/NFR-008: any signed-in user may view an item's bookings for a day, within 2s at scale.
  router.get('/api/equipment/:id/bookings', (req, res) => {
    requireUser(req, store);
    if (!req.query.date) throw new HttpError(400, 'Missing required field: date');
    const item = store.collection('equipment').get(req.params.id);
    if (!item) throw new HttpError(404, 'Equipment not found');

    const all = store.collection('bookings').all({ itemId: item.id });
    const matching = all
      .filter(b => formatInTimeZone(b.startTime).slice(0, 10) === req.query.date)
      .sort((a, b) => new Date(a.startTime).getTime() - new Date(b.startTime).getTime())
      .map(b => ({
        id: b.id,
        startTime: b.startTime,
        endTime: b.endTime,
        startDisplay: formatInTimeZone(b.startTime),
        endDisplay: formatInTimeZone(b.endTime),
        status: b.status,
        flagged: Boolean(b.flagged),
        flagReason: b.flagReason,
        bookerEmail: store.collection('users').get(b.userId)?.email || '',
      }));

    return res.json(matching);
  });
}

// Manager dashboard: utilisation, calibration due/overdue, open tickets — read-only, lab_manager only.
import { HttpError } from '../lib/router.js';
import { requireRole } from './auth.js';

const DAY_MS = 24 * 60 * 60 * 1000;
const normalize = s => String(s || '').trim().toLowerCase().replace(/[\s-]+/g, '_');

export default function register(router, store) {
  router.get('/api/dashboard', (req) => {
    // FR-021: only a lab manager may view the dashboard.
    const user = requireRole(req, store, ['lab_manager']);

    const { startDate, endDate } = req.query || {};
    if (startDate === undefined || startDate === null || String(startDate).trim() === ''
      || endDate === undefined || endDate === null || String(endDate).trim() === '') {
      throw new HttpError(400, 'startDate and endDate are required');
    }

    const start = new Date(`${startDate}T00:00:00.000Z`);
    const end = new Date(`${endDate}T00:00:00.000Z`);
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || end.getTime() < start.getTime()) {
      throw new HttpError(400, 'endDate must be on or after startDate');
    }

    // FR-021: weekdays in the range (Mon-Fri inclusive) drives the utilisation denominator.
    let weekdays = 0;
    for (let t = start.getTime(); t <= end.getTime(); t += DAY_MS) {
      const day = new Date(t).getUTCDay();
      if (day >= 1 && day <= 5) weekdays += 1;
    }

    const rangeStart = start.getTime();
    const rangeEnd = end.getTime() + DAY_MS;

    const equipment = store.collection('equipment').all().filter(item => normalize(item.status) !== 'retired');
    const bookings = store.collection('bookings').all({ status: 'active' });

    // FR-021: utilisation = booked hours overlapping the range / (8 * weekdays) * 100.
    const utilisation = equipment.map(item => {
      const itemBookings = bookings.filter(b => b.itemId === item.id);
      let overlapMs = 0;
      for (const b of itemBookings) {
        const bStart = new Date(b.startTime).getTime();
        const bEnd = new Date(b.endTime).getTime();
        const overlap = Math.min(bEnd, rangeEnd) - Math.max(bStart, rangeStart);
        if (overlap > 0) overlapMs += overlap;
      }
      const bookedHours = Math.round((overlapMs / 3600000) * 100) / 100;
      const percentage = weekdays === 0 ? 0 : Math.round((bookedHours / (8 * weekdays)) * 10000) / 100;
      return { itemId: item.id, assetTag: item.assetTag, name: item.name, bookedHours, percentage };
    });

    // FR-021: calibration due within the next 14 days, or already overdue.
    const now = Date.now();
    const dueOrOverdueItems = [];
    for (const item of equipment) {
      if (!item.calibrationDueDate) continue;
      const due = new Date(item.calibrationDueDate).getTime();
      let status;
      if (due < now) status = 'Overdue';
      else if (due <= now + 14 * DAY_MS) status = 'Due soon';
      else continue;
      dueOrOverdueItems.push({ itemId: item.id, assetTag: item.assetTag, name: item.name, calibrationDueDate: item.calibrationDueDate, status });
    }

    // FR-021: every ticket currently Open or In progress, regardless of item status.
    // Tickets are written to two collections: 'tickets' (POST /api/tickets) and
    // 'maintenanceTickets' (the checkout-checkin damaged-item flow); union both.
    const tickets = [...store.collection('tickets').all(), ...store.collection('maintenanceTickets').all()];
    const openTickets = tickets
      .filter(t => ['open', 'in_progress'].includes(normalize(t.status)))
      .map(t => ({ ticketId: t.id, itemId: t.itemId, reportedBy: t.reportedBy, status: t.status, createdAt: t.createdAt }));

    return { utilisation, dueOrOverdueItems, openTickets };
  });
}

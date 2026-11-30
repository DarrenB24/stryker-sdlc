const EIGHT_HOURS_MS = 8 * 60 * 60 * 1000;
const THIRTY_DAYS_MS = 30 * 24 * 60 * 60 * 1000;

// FR-011: researcher-only booking limits (duration, lead time, unended-booking cap)
export function validateResearcherLimits({ role, startTime, endTime, now, unendedBookingCountForUser } = {}) {
  if (role !== 'researcher') {
    return { ok: true };
  }

  const start = new Date(startTime).getTime();
  const end = new Date(endTime).getTime();
  const nowMs = new Date(now).getTime();

  if (end - start > EIGHT_HOURS_MS) {
    return { ok: false, field: 'endTime', message: 'Researcher bookings cannot exceed 8 hours.' };
  }

  if (start - nowMs > THIRTY_DAYS_MS) {
    return { ok: false, field: 'startTime', message: 'Researcher bookings cannot start more than 30 days from now.' };
  }

  if (unendedBookingCountForUser >= 3) {
    return { ok: false, message: 'Researchers may not hold more than 3 bookings that have not yet ended.' };
  }

  return { ok: true };
}

export default validateResearcherLimits;

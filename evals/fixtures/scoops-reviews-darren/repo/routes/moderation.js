// Staff review moderation: hide, unhide, remove. Operates directly on the shared 'reviews'
// collection; never imports routes/reviews.js (architecture forbids importing between route files).
import { HttpError } from '../lib/router.js';

const STAFF_EMAILS = ['staff@scoops.test'];

function isStaff(email) {
  return STAFF_EMAILS.includes(String(email).toLowerCase());
}

// Reads req.cookies.sid, looks up a non-expired session, and loads the member it belongs to.
function resolveSession(store, req) {
  const sid = req.cookies?.sid;
  if (!sid) return { member: null };
  const session = store.collection('sessions').all({ token: sid })[0];
  if (!session || new Date(session.expiresAt).getTime() <= Date.now()) return { member: null };
  return { member: store.collection('members').get(session.memberId) };
}

function requireStaff(store, req) {
  const { member } = resolveSession(store, req);
  if (!member) throw new HttpError(401, 'You must be signed in.');
  if (!isStaff(member.email)) throw new HttpError(403, 'Only staff can moderate reviews.');
  return member;
}

function validateReason(reason) {
  if (reason !== undefined && reason !== null && String(reason).length > 500) {
    throw new HttpError(400, 'Reason must be 500 characters or fewer.');
  }
}

export default function register(router, store) {
  router.post('/api/reviews/:id/hide', (req) => {
    const member = requireStaff(store, req);
    const { reason } = req.body || {};
    validateReason(reason);

    const reviews = store.collection('reviews');
    const review = reviews.get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found.');
    if (review.status === 'removed') throw new HttpError(400, 'This review has already been removed.');

    const updated = reviews.update(review.id, {
      status: 'hidden',
      moderationReason: reason || null,
      moderatedBy: member.id,
      moderatedAt: new Date().toISOString(),
    });
    return { id: updated.id, status: 'hidden' };
  });

  router.post('/api/reviews/:id/unhide', (req) => {
    const member = requireStaff(store, req);

    const reviews = store.collection('reviews');
    const review = reviews.get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found.');
    if (review.status !== 'hidden') throw new HttpError(400, 'This review is not currently hidden.');

    const updated = reviews.update(review.id, {
      status: 'visible',
      moderatedBy: member.id,
      moderatedAt: new Date().toISOString(),
    });
    return { id: updated.id, status: 'visible' };
  });

  router.post('/api/reviews/:id/remove', (req) => {
    const member = requireStaff(store, req);
    const { reason } = req.body || {};
    validateReason(reason);

    const reviews = store.collection('reviews');
    const review = reviews.get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found.');
    if (review.status === 'removed') throw new HttpError(400, 'This review has already been removed.');

    const updated = reviews.update(review.id, {
      status: 'removed',
      moderationReason: reason || null,
      moderatedBy: member.id,
      moderatedAt: new Date().toISOString(),
    });
    return { id: updated.id, status: 'removed' };
  });
}

// Member review submission, edit and delete on top of the shared 'flavors'/'members'/'sessions' collections.
import { HttpError } from '../lib/router.js';

// Reads req.cookies.sid, looks up a non-expired session, and loads the member it belongs to.
function resolveSession(store, req) {
  const sid = req.cookies?.sid;
  if (!sid) return { member: null };
  const session = store.collection('sessions').all({ token: sid })[0];
  if (!session || new Date(session.expiresAt).getTime() <= Date.now()) return { member: null };
  return { member: store.collection('members').get(session.memberId) };
}

function isValidRating(v) {
  return Number.isInteger(Number(v)) && Number(v) >= 1 && Number(v) <= 5;
}

function normalizeText(v) {
  return v === undefined || v === null ? '' : String(v);
}

export default function register(router, store) {
  router.post('/api/flavors/:id/reviews', (req, res) => {
    const { member } = resolveSession(store, req);
    if (!member) throw new HttpError(401, 'You must be signed in to leave a review.');

    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'This flavor could not be found.');

    const { rating, text: rawText } = req.body || {};
    if (!isValidRating(rating)) throw new HttpError(400, 'Rating must be between 1 and 5 stars.');

    const text = normalizeText(rawText);
    if (text.length > 2000) throw new HttpError(400, 'Review text must be 2000 characters or fewer.');

    const existing = store.collection('reviews').all({ flavorId: flavor.id, memberId: member.id });
    if (existing.some(r => r.status === 'visible' || r.status === 'hidden')) {
      throw new HttpError(400, "You've already reviewed this flavor.");
    }

    const review = store.collection('reviews').insert({
      flavorId: flavor.id,
      memberId: member.id,
      rating: Number(rating),
      text,
      status: 'visible',
    });

    res.status(201);
    return { id: review.id, flavorId: review.flavorId, rating: review.rating, text: review.text, status: review.status, createdAt: review.createdAt };
  });

  router.patch('/api/reviews/:id', (req, res) => {
    const { member } = resolveSession(store, req);
    if (!member) throw new HttpError(401, 'You must be signed in to leave a review.');

    const review = store.collection('reviews').get(req.params.id);
    if (!review || review.status === 'removed') throw new HttpError(404, 'Review not found.');
    if (review.memberId !== member.id) throw new HttpError(403, 'You can only edit your own review.');
    if (review.status === 'hidden') throw new HttpError(403, "Your review is locked while it's under review by staff.");

    const { rating, text: rawText } = req.body || {};
    if (rating !== undefined && !isValidRating(rating)) throw new HttpError(400, 'Rating must be between 1 and 5 stars.');
    if (rawText !== undefined && normalizeText(rawText).length > 2000) {
      throw new HttpError(400, 'Review text must be 2000 characters or fewer.');
    }

    const patch = {};
    if (rating !== undefined) patch.rating = Number(rating);
    if (rawText !== undefined) patch.text = normalizeText(rawText);

    const updated = store.collection('reviews').update(review.id, patch);
    return { id: updated.id, rating: updated.rating, text: updated.text, updatedAt: updated.updatedAt };
  });

  router.delete('/api/reviews/:id', (req) => {
    const { member } = resolveSession(store, req);
    if (!member) throw new HttpError(401, 'You must be signed in to leave a review.');

    const review = store.collection('reviews').get(req.params.id);
    if (!review || review.status === 'removed') throw new HttpError(404, 'Review not found.');
    if (review.memberId !== member.id) throw new HttpError(403, 'You can only edit your own review.');
    if (review.status === 'hidden') throw new HttpError(403, "Your review is locked while it's under review by staff.");

    const updated = store.collection('reviews').update(review.id, { status: 'removed' });
    return { id: updated.id, status: updated.status };
  });

  router.get('/api/flavors/:id/my-review', (req) => {
    const { member } = resolveSession(store, req);
    if (!member) throw new HttpError(401, 'You must be signed in to leave a review.');

    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'This flavor could not be found.');

    const review = store.collection('reviews')
      .all({ flavorId: flavor.id, memberId: member.id })
      .filter(r => r.status !== 'removed')[0];

    return { review: review ? { id: review.id, rating: review.rating, text: review.text, status: review.status } : null };
  });
}

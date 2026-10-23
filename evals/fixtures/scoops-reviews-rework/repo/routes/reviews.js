// Members submit, edit and delete their own reviews. After every create/edit/delete, the owning
// flavor's averageRating/reviewCount are recalculated from its 'visible' reviews (recalcFlavor).
// This is the authoritative review interface the moderation feature builds against.
import { HttpError } from '../lib/router.js';

function getCurrentMember(req, store) {
  const sid = req.cookies?.sid;
  if (!sid) return null;
  const session = store.collection('sessions').get(sid);
  if (!session) return null;
  if (Date.now() > Date.parse(session.expiresAt)) return null;
  const member = store.collection('members').get(session.memberId);
  if (!member) return null;
  return member;
}

function requireMember(req, store) {
  const member = getCurrentMember(req, store);
  if (!member) throw new HttpError(401, 'Not signed in');
  return member;
}

function recalcFlavor(flavorId, store) {
  const visible = store.collection('reviews').all({ flavorId, status: 'visible' });
  const reviewCount = visible.length;
  const averageRating = reviewCount === 0 ? null : Math.round((visible.reduce((s, r) => s + r.rating, 0) / reviewCount) * 10) / 10;
  store.collection('flavors').update(flavorId, { averageRating, reviewCount });
}

function validateRating(rating) {
  if (!Number.isInteger(rating) || rating < 1 || rating > 5) throw new HttpError(400, 'Rating must be an integer between 1 and 5');
}

function validateText(text) {
  if (text !== undefined && text !== null && String(text).length > 2000) throw new HttpError(400, 'Review text must be 2000 characters or fewer');
}

export default function register(router, store) {
  router.get('/api/reviews/mine', (req, res) => {
    const member = requireMember(req, store);
    const reviews = store.collection('reviews').all({ memberId: member.id })
      .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
      .map(review => ({
        id: review.id,
        flavorId: review.flavorId,
        flavorName: store.collection('flavors').get(review.flavorId)?.name ?? '',
        rating: review.rating,
        text: review.text,
        status: review.status,
        createdAt: review.createdAt,
        updatedAt: review.updatedAt,
      }));
    res.json({ reviews });
  });

  router.post('/api/reviews', (req, res) => {
    const member = requireMember(req, store);
    const { flavorId, rating, text } = req.body || {};
    if (!flavorId) throw new HttpError(400, 'flavorId is required');
    const flavor = store.collection('flavors').get(flavorId);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'Flavor not found');
    validateRating(rating);
    validateText(text);
    const blocked = store.collection('reviews').all({ memberId: member.id, flavorId }).some(r => r.status === 'visible' || r.status === 'hidden');
    if (blocked) throw new HttpError(400, 'You already have a review for this flavor');

    const review = store.collection('reviews').insert({
      flavorId,
      memberId: member.id,
      rating,
      text: text ?? null,
      status: 'visible',
      moderationReason: null,
      moderatedAt: null,
    });
    recalcFlavor(flavorId, store);
    res.status(201).json({ review: { id: review.id, flavorId: review.flavorId, rating: review.rating, text: review.text, status: review.status, createdAt: review.createdAt } });
  });

  router.put('/api/reviews/:id', (req, res) => {
    const member = requireMember(req, store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');
    if (review.memberId !== member.id) throw new HttpError(403, 'You can only modify your own reviews');
    if (review.status !== 'visible') throw new HttpError(403, 'This review is locked and cannot be edited');

    const { rating, text } = req.body || {};
    const patch = {};
    if (rating !== undefined) {
      validateRating(rating);
      patch.rating = rating;
    }
    if (text !== undefined) {
      validateText(text);
      patch.text = text;
    }
    const updated = store.collection('reviews').update(review.id, patch);
    recalcFlavor(review.flavorId, store);
    res.json({ review: updated });
  });

  router.delete('/api/reviews/:id', (req, res) => {
    const member = requireMember(req, store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');
    if (review.memberId !== member.id) throw new HttpError(403, 'You can only modify your own reviews');
    if (review.status === 'hidden') throw new HttpError(403, 'This review cannot be deleted while hidden');
    if (review.status === 'removed') throw new HttpError(400, 'This review has already been removed');

    store.collection('reviews').remove(review.id);
    recalcFlavor(review.flavorId, store);
    res.json({});
  });
}

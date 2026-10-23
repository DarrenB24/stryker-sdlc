// Staff review moderation: hide, unhide and remove reviews. After every action, the affected
// flavor's averageRating/reviewCount are recalculated from its 'visible' reviews (recalcFlavor),
// using the same formula as TASK-003's reviews.js.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { HttpError } from '../lib/router.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

function loadStaffAllowlist() {
  const file = process.env.STAFF_ALLOWLIST_FILE || join(ROOT, 'data', 'staff-allowlist.json');
  try {
    const list = JSON.parse(readFileSync(file, 'utf8'));
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

function requireStaff(req, store) {
  const sid = req.cookies?.sid;
  let member = null;
  if (sid) {
    const session = store.collection('sessions').get(sid);
    if (session && Date.now() <= Date.parse(session.expiresAt)) {
      member = store.collection('members').get(session.memberId) ?? null;
    }
  }
  const allowlist = loadStaffAllowlist();
  const isStaff = member && allowlist.some(e => String(e).toLowerCase() === member.email.toLowerCase());
  if (!member || !isStaff) throw new HttpError(403, 'Staff access required');
  return member;
}

function recalcFlavor(flavorId, store) {
  const visible = store.collection('reviews').all({ flavorId, status: 'visible' });
  const reviewCount = visible.length;
  const averageRating = reviewCount === 0 ? null : Math.round((visible.reduce((s, r) => s + r.rating, 0) / reviewCount) * 10) / 10;
  store.collection('flavors').update(flavorId, { averageRating, reviewCount });
}

export default function register(router, store) {
  router.get('/api/moderation/reviews', (req, res) => {
    requireStaff(req, store);
    const reviews = store.collection('reviews').all()
      .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
      .map(review => ({
        id: review.id,
        flavorId: review.flavorId,
        flavorName: store.collection('flavors').get(review.flavorId)?.name ?? '',
        authorDisplayName: store.collection('members').get(review.memberId)?.displayName ?? '',
        rating: review.rating,
        text: review.text,
        status: review.status,
        moderationReason: review.moderationReason,
        moderatedAt: review.moderatedAt,
        createdAt: review.createdAt,
      }));
    res.json({ reviews });
  });

  router.post('/api/moderation/reviews/:id/hide', (req, res) => {
    requireStaff(req, store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');
    if (review.status !== 'visible') throw new HttpError(400, 'Review is already hidden or removed');

    const updated = store.collection('reviews').update(review.id, {
      status: 'hidden',
      moderationReason: req.body?.reason ?? null,
      moderatedAt: new Date().toISOString(),
    });
    recalcFlavor(review.flavorId, store);
    res.json({ review: updated });
  });

  router.post('/api/moderation/reviews/:id/unhide', (req, res) => {
    requireStaff(req, store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');
    if (review.status !== 'hidden') throw new HttpError(400, 'Review is not currently hidden');

    const updated = store.collection('reviews').update(review.id, {
      status: 'visible',
      moderatedAt: new Date().toISOString(),
    });
    recalcFlavor(review.flavorId, store);
    res.json({ review: updated });
  });

  router.post('/api/moderation/reviews/:id/remove', (req, res) => {
    requireStaff(req, store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');
    if (review.status === 'removed') throw new HttpError(400, 'Review is already removed');

    store.collection('reviews').update(review.id, {
      status: 'removed',
      moderationReason: req.body?.reason ?? null,
      moderatedAt: new Date().toISOString(),
    });
    recalcFlavor(review.flavorId, store);
    res.json({});
  });
}

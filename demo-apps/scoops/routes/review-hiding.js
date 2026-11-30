// Staff hides a review, one-way: POST /api/reviews/:id/hide.
import { HttpError } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

export default function register(router, store) {
  router.post('/api/reviews/:id/hide', (req) => {
    // FR-017: hiding requires a signed-in staff account
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Sign in required');
    if (!user.isStaff) throw new HttpError(403, 'Staff only');

    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');

    // FR-017: hiding an already-hidden review is idempotent, no un-hide action exists
    if (review.status === 'hidden') return { review };

    const updated = store.collection('reviews').update(review.id, { status: 'hidden' });
    return { review: updated };
  });
}

// Author deletes their own review; staff removes any review.
import { HttpError } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

export default function register(router, store) {
  // FR-015/FR-018: DELETE /api/reviews/:id - author or staff only, permanent removal.
  router.delete('/api/reviews/:id', (req) => {
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Not signed in');

    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'Review not found');

    if (review.accountId !== user.id && !user.isStaff) {
      throw new HttpError(403, 'Not permitted to delete this review');
    }

    store.collection('reviews').remove(review.id);
    return {};
  });
}

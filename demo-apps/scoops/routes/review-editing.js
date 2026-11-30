import { HttpError } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

export const REVIEW_NOT_FOUND = 'Review not found';
export const FORBIDDEN_MESSAGE = 'Not authorized to edit this review';
export const RATING_RANGE_ERROR = 'Rating must be a whole number from 1 to 5';
export const TEXT_LENGTH_ERROR = 'Review text must be 2000 characters or fewer';

export default function register(router, store) {
  router.put('/api/reviews/:id', (req) => {
    const review = store.collection('reviews').get(req.params.id);
    // FR-014: editing a review id that doesn't exist is refused with 404
    if (!review) throw new HttpError(404, REVIEW_NOT_FOUND);

    const user = sessionUser(store, req);
    const authorized = Boolean(user) && (user.id === review.accountId || user.isStaff);
    // FR-014: only the review's author or a staff account may edit it
    if (!authorized) throw new HttpError(403, FORBIDDEN_MESSAGE);

    const patch = {};

    if (req.body?.rating !== undefined && req.body.rating !== null) {
      const rating = Number(req.body.rating);
      // FR-014: a new rating outside 1-5 is rejected with 400
      if (!Number.isInteger(rating) || rating < 1 || rating > 5) throw new HttpError(400, RATING_RANGE_ERROR);
      patch.rating = rating;
    }

    if (req.body?.text !== undefined) {
      const text = req.body.text;
      // FR-014: new text exceeding 2000 characters is rejected with 400
      if (text !== null && String(text).length > 2000) throw new HttpError(400, TEXT_LENGTH_ERROR);
      patch.text = text === null || text === '' ? null : String(text);
    }

    // FR-014: status is never included in the patch, so a hidden review stays hidden
    const updated = store.collection('reviews').update(review.id, patch);
    return { review: updated };
  });
}

// Member writes a review: POST /api/reviews.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

export const AUTH_ERROR = 'Not signed in';
export const FLAVOR_NOT_FOUND = 'Flavor not found';
export const RATING_RANGE_ERROR = 'Rating must be a whole number from 1 to 5';
export const TEXT_LENGTH_ERROR = 'Review text must be 2000 characters or fewer';
export const DUPLICATE_REVIEW_MESSAGE = 'You have already reviewed this flavor — edit your review below instead';

export default function register(router, store) {
  router.post('/api/reviews', (req) => {
    // FR-013: only a signed-in account may write a review
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, AUTH_ERROR);

    // FR-013: the flavor being reviewed must exist
    const flavor = store.collection('flavors').get(req.body?.flavorId);
    if (!flavor) throw new HttpError(404, FLAVOR_NOT_FOUND);

    requireFields(req.body, ['rating']);

    // FR-013: rating must be a whole number from 1 to 5
    const rating = Number(req.body.rating);
    if (!Number.isInteger(rating) || rating < 1 || rating > 5) throw new HttpError(400, RATING_RANGE_ERROR);

    // FR-013: optional text, up to 2000 characters
    const text = req.body.text;
    if (text !== undefined && text !== null && String(text).length > 2000) throw new HttpError(400, TEXT_LENGTH_ERROR);

    // DEC-002: reject a second review attempt on the same flavor by the same account
    if (store.collection('reviews').all({ flavorId: flavor.id, accountId: user.id }).length) {
      throw new HttpError(400, DUPLICATE_REVIEW_MESSAGE);
    }

    const review = store.collection('reviews').insert({
      flavorId: flavor.id,
      accountId: user.id,
      rating,
      text: (text === undefined || text === null || text === '') ? null : String(text),
      status: 'visible',
    });

    return { review };
  });
}

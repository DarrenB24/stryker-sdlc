// DELETE /api/flavors/:id — staff removes a flavor, cascading its reviews (UR-007).
import { HttpError } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

export default function register(router, store) {
  router.delete('/api/flavors/:id', (req) => {
    // FR-011: a visitor who is not signed in is refused with 401.
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Not signed in');

    // FR-011: a signed-in account without staff privileges is refused with 403.
    if (!user.isStaff) throw new HttpError(403, 'Staff access required');

    // FR-011: removal targeting a flavor id that does not exist returns 404.
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'Flavor not found');

    // FR-011: deleting a flavor permanently deletes every one of its reviews (cascade, no orphans).
    for (const review of store.collection('reviews').all({ flavorId: flavor.id })) {
      store.collection('reviews').remove(review.id);
    }
    store.collection('flavors').remove(flavor.id);

    return {};
  });
}

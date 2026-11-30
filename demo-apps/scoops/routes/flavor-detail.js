// FR-006: flavor detail with average rating and visible reviews only
import { HttpError } from '../lib/router.js';

export default function register(router, store) {
  router.get('/api/flavors/:id', (req) => {
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'Flavor not found');

    const visible = store.collection('reviews').all({ flavorId: flavor.id, status: 'visible' });
    // FR-006: average is computed over visible reviews only, null when there are none
    const averageRating = visible.length ? visible.reduce((sum, r) => sum + r.rating, 0) / visible.length : null;

    const users = store.collection('users');
    return {
      flavor: { id: flavor.id, name: flavor.name, description: flavor.description, tags: flavor.tags ?? [] },
      averageRating,
      reviews: visible.map(r => ({
        id: r.id,
        rating: r.rating,
        text: r.text ?? '',
        authorEmail: users.get(r.accountId)?.email ?? null,
        createdAt: r.createdAt,
      })),
    };
  });
}

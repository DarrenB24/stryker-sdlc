// Public, read-only flavor catalog: browsing, detail and search/filter/sort.
// Owns the 'flavors' and 'tags' collections. Reads (never writes) 'reviews' and 'members',
// which are owned by the reviews task.
import { HttpError } from '../lib/router.js';

export function parseTagsParam(raw) {
  if (raw === undefined || raw === '') return [];
  return raw.split(',').map(part => part.trim()).filter(Boolean);
}

export function validateMinRating(raw) {
  if (raw === undefined || raw === '') return null;
  const n = Number(raw);
  if (!Number.isInteger(n) || n < 1 || n > 5) {
    throw new HttpError(400, 'minRating must be an integer between 1 and 5');
  }
  return n;
}

export function queryFlavors(flavors, { q = '', tags = [], minRating = null, sort = 'name' } = {}) {
  const needle = q.toLowerCase();
  const filtered = flavors.filter(record => {
    const matchesQ = q === '' || record.name.toLowerCase().includes(needle);
    const matchesTags = tags.length === 0 || record.tags.some(t => tags.includes(t));
    const matchesRating = minRating === null || (record.reviewCount > 0 && record.averageRating >= minRating);
    return matchesQ && matchesTags && matchesRating;
  });
  const rated = filtered.filter(record => record.reviewCount > 0);
  const unrated = filtered.filter(record => record.reviewCount === 0);
  if (sort === 'rating') {
    rated.sort((a, b) => b.averageRating - a.averageRating || a.name.localeCompare(b.name));
  } else if (sort === 'popularity') {
    rated.sort((a, b) => b.reviewCount - a.reviewCount || a.name.localeCompare(b.name));
  } else {
    rated.sort((a, b) => a.name.localeCompare(b.name));
  }
  unrated.sort((a, b) => a.name.localeCompare(b.name));
  return [...rated, ...unrated];
}

export function toPublicFlavor(flavor) {
  return {
    id: flavor.id,
    name: flavor.name,
    description: flavor.description,
    tags: flavor.tags,
    averageRating: flavor.reviewCount === 0 ? null : flavor.averageRating,
    reviewCount: flavor.reviewCount,
    createdAt: flavor.createdAt,
    updatedAt: flavor.updatedAt,
  };
}

export function toDetailFlavor(flavor) {
  return {
    id: flavor.id,
    name: flavor.name,
    description: flavor.description,
    tags: flavor.tags,
    averageRating: flavor.reviewCount === 0 ? null : flavor.averageRating,
    reviewCount: flavor.reviewCount,
  };
}

export default function register(router, store) {
  router.get('/api/catalog/flavors', req => {
    const q = req.query.q ?? '';
    const tags = parseTagsParam(req.query.tags);
    const minRating = validateMinRating(req.query.minRating);
    const sort = req.query.sort ?? 'name';
    const active = store.collection('flavors').all({ status: 'active' });
    const flavors = queryFlavors(active, { q, tags, minRating, sort }).map(toPublicFlavor);
    return { flavors };
  });

  router.get('/api/catalog/flavors/:id', req => {
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'Flavor not found');
    const reviews = store.collection('reviews').all({ flavorId: flavor.id, status: 'visible' })
      .sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt))
      .map(review => ({
        id: review.id,
        displayName: store.collection('members').get(review.memberId)?.displayName ?? '',
        rating: review.rating,
        text: review.text,
        createdAt: review.createdAt,
      }));
    return { flavor: toDetailFlavor(flavor), reviews };
  });

  router.get('/api/catalog/tags', () => {
    const tags = store.collection('tags').all()
      .map(t => ({ id: t.id, name: t.name }))
      .sort((a, b) => a.name.localeCompare(b.name));
    return { tags };
  });
}

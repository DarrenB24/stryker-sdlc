// Flavor/Review data helpers: tag normalization, rating/text validation, and the average_rating
// and popularity aggregates computed from visible reviews (DEC-001, DEC-004, TR-018..TR-022).

export const MAX_TEXT_LENGTH = 2000;

// Trims whitespace and lowercases a single tag for storage and filtering (data.tags_governance).
export function normalizeTag(tag) {
  return String(tag ?? '').trim().toLowerCase();
}

export function normalizeTags(tags) {
  if (!Array.isArray(tags)) return [];
  return tags.map(normalizeTag).filter(tag => tag !== '');
}

export function isValidRating(rating) {
  return Number.isInteger(rating) && rating >= 1 && rating <= 5;
}

// Strips HTML tags from review text before storage (DEC-010: plain text only).
export function sanitizeText(text) {
  return String(text ?? '').replace(/<[^>]*>/g, '');
}

export function isValidText(text) {
  return typeof text !== 'string' || text.length <= MAX_TEXT_LENGTH;
}

// Arithmetic mean of visible review ratings, rounded to 2 decimal places; 0 when there are none.
export function computeAverageRating(visibleReviews) {
  if (!visibleReviews.length) return 0;
  const sum = visibleReviews.reduce((total, review) => total + review.rating, 0);
  return Math.round((sum / visibleReviews.length) * 100) / 100;
}

export function computePopularity(visibleReviews) {
  return visibleReviews.length;
}

// Recomputes and persists a flavor's average_rating and popularity from its currently visible
// (not hidden, not deleted) reviews. Call this after any review
// create/edit/delete/hide/unhide/remove (DEC-001, DEC-004).
export function recalcFlavorAggregates(store, flavorId) {
  const flavor = store.collection('flavors').get(flavorId);
  if (!flavor) return undefined;
  const visible = store.collection('reviews').all({ flavor_id: flavorId, hidden: false, deleted: false });
  return store.collection('flavors').update(flavorId, {
    average_rating: computeAverageRating(visible),
    popularity: computePopularity(visible),
  });
}

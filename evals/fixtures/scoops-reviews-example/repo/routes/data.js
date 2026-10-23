// Flavor and Review CRUD with validation and computed aggregates (TR-018..TR-022).
import { HttpError, requireFields } from '../lib/router.js';
import { getSession, isSessionValid, requireSession, requireStaff } from '../lib/auth.js';
import {
  normalizeTag,
  normalizeTags,
  isValidRating,
  isValidText,
  sanitizeText,
  recalcFlavorAggregates,
} from '../lib/data.js';

function currentSession(store, sessionId) {
  const session = getSession(store, sessionId);
  return isSessionValid(session) ? session : null;
}

function isStaffSession(session) {
  return session?.role === 'staff';
}

// TR-030: when the JSON-file persistence layer failed to load on startup, mutations cannot be
// trusted to persist, so they are rejected with a diagnostic 503 instead of silently succeeding.
function assertPersistenceAvailable(store) {
  if (store.getLoadError()) {
    throw new HttpError(503, 'SERVICE_UNAVAILABLE', 'Persistence layer unavailable');
  }
}

export default function register(router, store) {
  router.post('/api/flavors', (req, res) => {
    requireStaff(store, req.sessionId);
    assertPersistenceAvailable(store);
    requireFields(req.body, ['name']);
    if (req.body.tags !== undefined && !Array.isArray(req.body.tags)) {
      throw new HttpError(400, 'INVALID_TAGS', 'Tags must be an array of strings', ['tags']);
    }
    const flavor = store.collection('flavors').insert({
      name: String(req.body.name).trim(),
      description: req.body.description !== undefined ? String(req.body.description) : '',
      tags: normalizeTags(req.body.tags),
      average_rating: 0,
      popularity: 0,
      hidden: false,
    });
    res.status(201).json(flavor);
  });

  router.get('/api/flavors', (req, res) => {
    const session = currentSession(store, req.sessionId);
    const includeHidden = isStaffSession(session) && req.query.show_hidden === 'true';
    let flavors = store.collection('flavors').all();
    if (!includeHidden) flavors = flavors.filter(flavor => !flavor.hidden);
    if (req.query.name) {
      const needle = String(req.query.name).trim().toLowerCase();
      flavors = flavors.filter(flavor => flavor.name.toLowerCase().includes(needle));
    }
    if (req.query.tags) {
      const wanted = String(req.query.tags).split(',').map(normalizeTag).filter(Boolean);
      flavors = flavors.filter(flavor => wanted.every(tag => flavor.tags.includes(tag)));
    }
    if (req.query.min_rating !== undefined) {
      const minRating = Number(req.query.min_rating);
      flavors = flavors.filter(flavor => flavor.average_rating >= minRating);
    }
    if (req.query.sort === 'popularity') {
      flavors = [...flavors].sort((a, b) => (
        b.popularity - a.popularity
        || b.average_rating - a.average_rating
        || a.name.localeCompare(b.name)
      ));
    } else if (req.query.sort === 'rating') {
      flavors = [...flavors].sort((a, b) => (
        b.average_rating - a.average_rating
        || a.name.localeCompare(b.name)
      ));
    }
    res.json(flavors);
  });

  router.get('/api/flavors/:id', (req, res) => {
    const session = currentSession(store, req.sessionId);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');
    if (flavor.hidden && !isStaffSession(session)) {
      throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');
    }
    let reviews = store.collection('reviews').all({ flavor_id: flavor.id, deleted: false });
    if (!isStaffSession(session)) reviews = reviews.filter(review => !review.hidden);
    res.json({ ...flavor, reviews });
  });

  router.put('/api/flavors/:id', (req, res) => {
    requireStaff(store, req.sessionId);
    assertPersistenceAvailable(store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');
    const patch = {};
    if (req.body.name !== undefined) {
      if (String(req.body.name).trim() === '') throw new HttpError(400, 'INVALID_NAME', 'Name cannot be empty', ['name']);
      patch.name = String(req.body.name).trim();
    }
    if (req.body.description !== undefined) patch.description = String(req.body.description);
    if (req.body.tags !== undefined) {
      if (!Array.isArray(req.body.tags)) throw new HttpError(400, 'INVALID_TAGS', 'Tags must be an array of strings', ['tags']);
      patch.tags = normalizeTags(req.body.tags);
    }
    const updated = store.collection('flavors').update(req.params.id, patch);
    res.json(updated);
  });

  router.patch('/api/flavors/:id', (req, res) => {
    requireStaff(store, req.sessionId);
    assertPersistenceAvailable(store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');
    if (typeof req.body.hidden !== 'boolean') {
      throw new HttpError(400, 'MISSING_FIELDS', 'hidden (boolean) is required', ['hidden']);
    }
    const updated = store.collection('flavors').update(req.params.id, { hidden: req.body.hidden });
    res.json(updated);
  });

  router.delete('/api/flavors/:id', (req, res) => {
    requireStaff(store, req.sessionId);
    assertPersistenceAvailable(store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');
    store.collection('flavors').update(req.params.id, { hidden: true });
  });

  router.post('/api/reviews', (req, res) => {
    const session = requireSession(store, req.sessionId);
    assertPersistenceAvailable(store);
    requireFields(req.body, ['flavor_id', 'rating']);
    const fields = [];
    if (!isValidRating(req.body.rating)) fields.push('rating');
    const text = req.body.text !== undefined ? sanitizeText(req.body.text) : undefined;
    if (!isValidText(text)) fields.push('text');
    if (fields.length) throw new HttpError(400, 'VALIDATION_ERROR', 'Invalid review fields', fields);

    const flavor = store.collection('flavors').get(req.body.flavor_id);
    if (!flavor || flavor.hidden) throw new HttpError(404, 'NOT_FOUND', 'Flavor not found');

    const duplicates = store.collection('reviews').all({ flavor_id: req.body.flavor_id, author_id: session.email, hidden: false, deleted: false });
    if (duplicates.length) {
      throw new HttpError(409, 'DUPLICATE_REVIEW', 'You have already reviewed this flavor; edit your existing review instead', ['flavor_id']);
    }

    const review = store.collection('reviews').insert({
      flavor_id: req.body.flavor_id,
      author_id: session.email,
      rating: req.body.rating,
      text: text ?? '',
      hidden: false,
      deleted: false,
    });
    recalcFlavorAggregates(store, flavor.id);
    res.status(201).json(review);
  });

  router.get('/api/reviews', (req, res) => {
    const session = currentSession(store, req.sessionId);
    const filter = req.query.flavor_id ? { flavor_id: req.query.flavor_id, deleted: false } : { deleted: false };
    let reviews = store.collection('reviews').all(filter);
    if (!isStaffSession(session)) reviews = reviews.filter(review => !review.hidden);
    res.json(reviews);
  });

  router.get('/api/reviews/:id', (req, res) => {
    const review = store.collection('reviews').get(req.params.id);
    if (!review || review.deleted) throw new HttpError(404, 'NOT_FOUND', 'Review not found');
    if (review.hidden && !isStaffSession(currentSession(store, req.sessionId))) {
      throw new HttpError(404, 'NOT_FOUND', 'Review not found');
    }
    res.json(review);
  });

  router.put('/api/reviews/:id', (req, res) => {
    const session = requireSession(store, req.sessionId);
    assertPersistenceAvailable(store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review || review.deleted) throw new HttpError(404, 'NOT_FOUND', 'Review not found');
    if (review.author_id !== session.email && session.role !== 'staff') {
      throw new HttpError(403, 'FORBIDDEN', 'Only the author or staff can edit this review');
    }

    const fields = [];
    const patch = {};
    if (req.body.rating !== undefined) {
      if (!isValidRating(req.body.rating)) fields.push('rating');
      else patch.rating = req.body.rating;
    }
    if (req.body.text !== undefined) {
      const text = sanitizeText(req.body.text);
      if (!isValidText(text)) fields.push('text');
      else patch.text = text;
    }
    if (fields.length) throw new HttpError(400, 'VALIDATION_ERROR', 'Invalid review fields', fields);

    const updated = store.collection('reviews').update(req.params.id, patch);
    recalcFlavorAggregates(store, updated.flavor_id);
    res.json(updated);
  });

  router.patch('/api/reviews/:id', (req, res) => {
    requireStaff(store, req.sessionId);
    assertPersistenceAvailable(store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review) throw new HttpError(404, 'NOT_FOUND', 'Review not found');
    if (typeof req.body.hidden !== 'boolean') {
      throw new HttpError(400, 'MISSING_FIELDS', 'hidden (boolean) is required', ['hidden']);
    }
    const updated = store.collection('reviews').update(req.params.id, { hidden: req.body.hidden });
    recalcFlavorAggregates(store, updated.flavor_id);
    res.json(updated);
  });

  router.delete('/api/reviews/:id', (req, res) => {
    const session = requireSession(store, req.sessionId);
    assertPersistenceAvailable(store);
    const review = store.collection('reviews').get(req.params.id);
    if (!review || review.deleted) throw new HttpError(404, 'NOT_FOUND', 'Review not found');
    if (session.email === review.author_id) {
      store.collection('reviews').update(req.params.id, { deleted: true });
    } else if (session.role === 'staff') {
      store.collection('reviews').remove(req.params.id);
    } else {
      throw new HttpError(403, 'FORBIDDEN', 'Only the author or staff can delete this review');
    }
    recalcFlavorAggregates(store, review.flavor_id);
  });
}

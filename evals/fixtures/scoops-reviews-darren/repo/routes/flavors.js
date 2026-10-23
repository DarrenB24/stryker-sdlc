// Flavor catalog: browse/search/filter/sort, detail view with embedded reviews, staff management.
import { HttpError } from '../lib/router.js';

const TAGS = ['dairy-free', 'vegan', 'gluten-free', 'nut-free', 'sugar-free', 'seasonal', 'classic', 'limited-edition'];

const STAFF_EMAILS = ['staff@scoops.test'];

function isStaff(email) {
  return STAFF_EMAILS.includes(String(email).toLowerCase());
}

// Duplicated from routes/auth.js: this file is self-contained and does not import auth.js.
function resolveSession(req, store) {
  const sid = req.cookies?.sid;
  if (!sid) return { member: null, session: null };
  const session = store.collection('sessions').all({ token: sid })[0];
  if (!session || new Date(session.expiresAt).getTime() <= Date.now()) return { member: null, session: null };
  const member = store.collection('members').get(session.memberId);
  return { member, session };
}

function requireStaff(req, store) {
  const { member } = resolveSession(req, store);
  if (!member) throw new HttpError(401, 'You must be signed in to manage the catalog.');
  if (!isStaff(member.email)) throw new HttpError(403, 'Only staff can manage the catalog.');
  return member;
}

function computeRating(store, flavorId) {
  const visible = store.collection('reviews').all({ flavorId }).filter(r => r.status === 'visible');
  const reviewCount = visible.length;
  const avgRating = reviewCount ? Math.round((visible.reduce((sum, r) => sum + r.rating, 0) / reviewCount) * 10) / 10 : null;
  return { avgRating, reviewCount };
}

function validateFlavorFields({ name, description, tags }, { partial = false } = {}) {
  const patch = {};
  if (!partial || name !== undefined) {
    const trimmedName = String(name ?? '').trim();
    if (trimmedName === '') throw new HttpError(400, 'Name is required.');
    patch.name = trimmedName;
  }
  if (!partial || description !== undefined) {
    const trimmedDescription = String(description ?? '').trim();
    if (trimmedDescription === '') throw new HttpError(400, 'Description is required.');
    patch.description = trimmedDescription;
  }
  if (!partial || tags !== undefined) {
    if (!Array.isArray(tags) || tags.length === 0) throw new HttpError(400, 'Select at least one tag.');
    if (!tags.every(tag => TAGS.includes(tag))) throw new HttpError(400, 'One or more selected tags are not valid.');
    patch.tags = tags;
  }
  return patch;
}

export default function register(router, store) {
  router.get('/api/tags', () => ({ tags: TAGS }));

  router.get('/api/flavors', (req) => {
    const { q, tags, minRating, sort } = req.query;
    let flavors = store.collection('flavors').all({ status: 'active' });

    if (q !== undefined && q !== '') {
      const needle = String(q).trim().toLowerCase();
      if (needle) flavors = flavors.filter(f => f.name.toLowerCase().includes(needle));
    }

    if (tags !== undefined && tags !== '') {
      const selected = String(tags).split(',').map(t => t.trim()).filter(Boolean);
      if (selected.length) flavors = flavors.filter(f => f.tags.some(t => selected.includes(t)));
    }

    let results = flavors.map(f => {
      const { avgRating, reviewCount } = computeRating(store, f.id);
      return { id: f.id, name: f.name, description: f.description, tags: f.tags, avgRating, reviewCount };
    });

    if (minRating !== undefined && minRating !== '') {
      const threshold = Number(minRating);
      if (Number.isFinite(threshold)) {
        results = results.filter(f => f.avgRating !== null && f.avgRating >= threshold);
      }
    }

    if (sort === 'rating') {
      results = results
        .map((f, index) => ({ f, index }))
        .sort((a, b) => {
          if (a.f.avgRating === null && b.f.avgRating === null) return a.index - b.index;
          if (a.f.avgRating === null) return 1;
          if (b.f.avgRating === null) return -1;
          if (a.f.avgRating !== b.f.avgRating) return b.f.avgRating - a.f.avgRating;
          return a.index - b.index;
        })
        .map(({ f }) => f);
    } else if (sort === 'popularity') {
      results = results
        .map((f, index) => ({ f, index }))
        .sort((a, b) => (b.f.reviewCount !== a.f.reviewCount ? b.f.reviewCount - a.f.reviewCount : a.index - b.index))
        .map(({ f }) => f);
    }

    return results;
  });

  router.post('/api/flavors', (req, res) => {
    const actor = requireStaff(req, store);
    const { name, description, tags } = req.body || {};
    const patch = validateFlavorFields({ name, description, tags });

    const flavor = store.collection('flavors').insert({
      name: patch.name,
      description: patch.description,
      tags: patch.tags,
      status: 'active',
      createdBy: actor.id,
    });

    res.status(201);
    return { id: flavor.id, name: flavor.name, description: flavor.description, tags: flavor.tags, status: flavor.status, createdAt: flavor.createdAt };
  });

  router.get('/api/flavors/:id', (req) => {
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'This flavor could not be found.');

    const { member } = resolveSession(req, store);
    const staff = member ? isStaff(member.email) : false;

    const reviews = store.collection('reviews')
      .all({ flavorId: req.params.id })
      .filter(r => (staff ? (r.status === 'visible' || r.status === 'hidden') : r.status === 'visible'))
      .map(r => ({
        id: r.id,
        authorDisplayName: store.collection('members').get(r.memberId)?.displayName ?? '',
        rating: r.rating,
        text: r.text,
        status: r.status,
        createdAt: r.createdAt,
        canEdit: Boolean(member) && member.id === r.memberId && r.status === 'visible',
      }));

    const { avgRating, reviewCount } = computeRating(store, req.params.id);

    return { id: flavor.id, name: flavor.name, description: flavor.description, tags: flavor.tags, avgRating, reviewCount, reviews };
  });

  router.patch('/api/flavors/:id', (req) => {
    requireStaff(req, store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status !== 'active') throw new HttpError(404, 'This flavor could not be found.');

    const { name, description, tags } = req.body || {};
    const patch = validateFlavorFields({ name, description, tags }, { partial: true });

    const updated = store.collection('flavors').update(req.params.id, patch);
    return { id: updated.id, name: updated.name, description: updated.description, tags: updated.tags, status: updated.status, updatedAt: updated.updatedAt };
  });

  router.delete('/api/flavors/:id', (req) => {
    requireStaff(req, store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor || flavor.status === 'archived') throw new HttpError(404, 'This flavor could not be found.');

    const now = new Date().toISOString();
    const updated = store.collection('flavors').update(req.params.id, { status: 'archived', archivedAt: now });
    return { id: updated.id, status: 'archived', archivedAt: updated.archivedAt };
  });
}

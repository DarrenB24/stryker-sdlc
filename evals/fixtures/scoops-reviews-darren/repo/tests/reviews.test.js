import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  formatCharCount,
  renderFlavorPicker,
  renderSubmitForm,
  renderEditForm,
  renderReviewItem,
  renderMyReviewsPanel,
} from '../public/features/reviews.js';

async function makeApp() {
  return await createApp();
}

function makeMember(store, overrides = {}) {
  return store.collection('members').insert({
    email: overrides.email || `member${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: 'salt:hash',
    displayName: overrides.displayName || 'Test Member',
  });
}

function makeSession(store, memberId, { expired = false } = {}) {
  const token = `tok-${Math.random().toString(36).slice(2)}`;
  const expiresAt = new Date(Date.now() + (expired ? -1000 : 86400000)).toISOString();
  store.collection('sessions').insert({ memberId, token, expiresAt });
  return token;
}

function authHeaders(token) {
  return { cookie: `sid=${token}` };
}

function makeFlavor(store, overrides = {}) {
  return store.collection('flavors').insert({
    name: overrides.name || 'Vanilla',
    description: overrides.description || 'Classic and simple',
    tags: overrides.tags || [],
    status: overrides.status || 'active',
    createdBy: overrides.createdBy || 'tester',
  });
}

function makeReview(store, overrides = {}) {
  return store.collection('reviews').insert({
    flavorId: overrides.flavorId,
    memberId: overrides.memberId,
    rating: overrides.rating ?? 4,
    text: overrides.text ?? '',
    status: overrides.status || 'visible',
  });
}

function extractInputTag(html, value) {
  const re = new RegExp(`<input[^>]*value="${value}"[^>]*>`);
  const match = html.match(re);
  return match ? match[0] : '';
}

// ---------------------------------------------------------------------------
// POST /api/flavors/:id/reviews
// ---------------------------------------------------------------------------

describe('POST /api/flavors/:id/reviews', () => {
  test('returns 401 when not signed in (AC-006.6)', async () => {
    const app = await makeApp();
    const flavor = makeFlavor(app.store);
    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5 });
    assert.equal(res.status, 401);
    assert.equal(res.body.error, 'You must be signed in to leave a review.');
    assert.equal(app.store.collection('reviews').all({}).length, 0);
  });

  test('returns 404 when flavor does not exist', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const res = await app.inject('POST', `/api/flavors/nonexistent/reviews`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'This flavor could not be found.');
  });

  test('returns 404 when flavor is archived', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store, { status: 'archived' });
    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'This flavor could not be found.');
  });

  test('returns 400 when rating is out of range (AC-006.2)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);

    for (const rating of [0, 6, 3.5, 'abc', undefined]) {
      const body = rating === undefined ? {} : { rating };
      const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, body, authHeaders(token));
      assert.equal(res.status, 400, `expected 400 for rating ${JSON.stringify(rating)}`);
      assert.equal(res.body.error, 'Rating must be between 1 and 5 stars.');
    }
    assert.equal(app.store.collection('reviews').all({}).length, 0);
  });

  test('returns 400 when text is over 2000 characters (AC-006.3)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    const longText = 'a'.repeat(2001);

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5, text: longText }, authHeaders(token));
    assert.equal(res.status, 400);
    assert.equal(res.body.error, 'Review text must be 2000 characters or fewer.');
    assert.equal(app.store.collection('reviews').all({}).length, 0);
  });

  test('returns 400 when member already has a visible review on the flavor (AC-006.4)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    makeReview(app.store, { flavorId: flavor.id, memberId: member.id, status: 'visible' });

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 400);
    assert.equal(res.body.error, "You've already reviewed this flavor.");
    assert.equal(app.store.collection('reviews').all({ flavorId: flavor.id, memberId: member.id }).length, 1);
  });

  test('returns 400 when member already has a hidden review on the flavor (AC-006.4)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    makeReview(app.store, { flavorId: flavor.id, memberId: member.id, status: 'hidden' });

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 400);
    assert.equal(res.body.error, "You've already reviewed this flavor.");
  });

  test('allows a new review when the prior review on the flavor was removed (AC-006.5)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    makeReview(app.store, { flavorId: flavor.id, memberId: member.id, status: 'removed' });

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 4, text: 'Second try' }, authHeaders(token));
    assert.equal(res.status, 201);
    assert.equal(res.body.status, 'visible');
    const reviews = app.store.collection('reviews').all({ flavorId: flavor.id, memberId: member.id });
    assert.equal(reviews.length, 2);
    assert.equal(reviews.some((r) => r.status === 'visible'), true);
  });

  test('creates a visible review on success (AC-006.1)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 4, text: 'Really tasty' }, authHeaders(token));
    assert.equal(res.status, 201);
    assert.equal(res.body.flavorId, flavor.id);
    assert.equal(res.body.rating, 4);
    assert.equal(res.body.text, 'Really tasty');
    assert.equal(res.body.status, 'visible');
    assert.equal(typeof res.body.id, 'string');
    assert.equal(typeof res.body.createdAt, 'string');

    const stored = app.store.collection('reviews').get(res.body.id);
    assert.equal(stored.memberId, member.id);
    assert.equal(stored.flavorId, flavor.id);
    assert.equal(stored.status, 'visible');
  });

  test('defaults text to an empty string when omitted', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);

    const res = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 3 }, authHeaders(token));
    assert.equal(res.status, 201);
    assert.equal(res.body.text, '');
  });
});

// ---------------------------------------------------------------------------
// PATCH /api/reviews/:id
// ---------------------------------------------------------------------------

describe('PATCH /api/reviews/:id', () => {
  test('returns 401 when not signed in', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5 });
    assert.equal(res.status, 401);
    assert.equal(res.body.error, 'You must be signed in to leave a review.');
  });

  test('returns 404 when the review does not exist', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);

    const res = await app.inject('PATCH', `/api/reviews/nonexistent`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'Review not found.');
  });

  test('returns 404 when the review has been removed', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, status: 'removed' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'Review not found.');
  });

  test('returns 403 when the signed-in member is not the author (AC-007.4)', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const other = makeMember(app.store);
    const otherToken = makeSession(app.store, other.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, rating: 3, text: 'orig' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5 }, authHeaders(otherToken));
    assert.equal(res.status, 403);
    assert.equal(res.body.error, 'You can only edit your own review.');

    const unchanged = app.store.collection('reviews').get(review.id);
    assert.equal(unchanged.rating, 3);
    assert.equal(unchanged.text, 'orig');
  });

  test("returns 403 and a locked message when the review is hidden (AC-007.5)", async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, rating: 3, text: 'orig', status: 'hidden' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 403);
    assert.equal(res.body.error, "Your review is locked while it's under review by staff.");

    const unchanged = app.store.collection('reviews').get(review.id);
    assert.equal(unchanged.rating, 3);
  });

  test('returns 400 when the new rating is out of range', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 7 }, authHeaders(token));
    assert.equal(res.status, 400);
    assert.equal(res.body.error, 'Rating must be between 1 and 5 stars.');
  });

  test('returns 400 when the new text is over 2000 characters', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { text: 'a'.repeat(2001) }, authHeaders(token));
    assert.equal(res.status, 400);
    assert.equal(res.body.error, 'Review text must be 2000 characters or fewer.');
  });

  test('updates the review and returns the new fields (AC-007.1)', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, rating: 2, text: 'meh' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5, text: 'Actually great' }, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.id, review.id);
    assert.equal(res.body.rating, 5);
    assert.equal(res.body.text, 'Actually great');
    assert.equal(typeof res.body.updatedAt, 'string');

    const stored = app.store.collection('reviews').get(review.id);
    assert.equal(stored.rating, 5);
    assert.equal(stored.text, 'Actually great');
  });

  test('a partial update of only rating leaves text unchanged', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, rating: 2, text: 'original text' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 5 }, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.rating, 5);
    assert.equal(res.body.text, 'original text');
  });

  test('a partial update of only text leaves rating unchanged', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, rating: 2, text: 'original text' });

    const res = await app.inject('PATCH', `/api/reviews/${review.id}`, { text: 'updated text' }, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.rating, 2);
    assert.equal(res.body.text, 'updated text');
  });
});

// ---------------------------------------------------------------------------
// DELETE /api/reviews/:id
// ---------------------------------------------------------------------------

describe('DELETE /api/reviews/:id', () => {
  test('returns 401 when not signed in', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('DELETE', `/api/reviews/${review.id}`);
    assert.equal(res.status, 401);
    assert.equal(res.body.error, 'You must be signed in to leave a review.');
  });

  test('returns 404 when the review does not exist', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);

    const res = await app.inject('DELETE', `/api/reviews/nonexistent`, undefined, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'Review not found.');
  });

  test('returns 404 when the review is already removed', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, status: 'removed' });

    const res = await app.inject('DELETE', `/api/reviews/${review.id}`, undefined, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'Review not found.');
  });

  test('returns 403 when the signed-in member is not the author (AC-007.4)', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const other = makeMember(app.store);
    const otherToken = makeSession(app.store, other.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('DELETE', `/api/reviews/${review.id}`, undefined, authHeaders(otherToken));
    assert.equal(res.status, 403);
    assert.equal(res.body.error, 'You can only edit your own review.');

    const unchanged = app.store.collection('reviews').get(review.id);
    assert.equal(unchanged.status, 'visible');
  });

  test("returns 403 and a locked message when the review is hidden (AC-007.5)", async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id, status: 'hidden' });

    const res = await app.inject('DELETE', `/api/reviews/${review.id}`, undefined, authHeaders(token));
    assert.equal(res.status, 403);
    assert.equal(res.body.error, "Your review is locked while it's under review by staff.");

    const unchanged = app.store.collection('reviews').get(review.id);
    assert.equal(unchanged.status, 'hidden');
  });

  test('deletes (soft-removes) the review on success (AC-007.2)', async () => {
    const app = await makeApp();
    const owner = makeMember(app.store);
    const token = makeSession(app.store, owner.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: owner.id });

    const res = await app.inject('DELETE', `/api/reviews/${review.id}`, undefined, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.id, review.id);
    assert.equal(res.body.status, 'removed');

    const stored = app.store.collection('reviews').get(review.id);
    assert.equal(stored.status, 'removed');
  });
});

// ---------------------------------------------------------------------------
// GET /api/flavors/:id/my-review
// ---------------------------------------------------------------------------

describe('GET /api/flavors/:id/my-review', () => {
  test('returns 401 when not signed in', async () => {
    const app = await makeApp();
    const flavor = makeFlavor(app.store);
    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`);
    assert.equal(res.status, 401);
    assert.equal(res.body.error, 'You must be signed in to leave a review.');
  });

  test('returns 404 when the flavor does not exist', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const res = await app.inject('GET', `/api/flavors/nonexistent/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'This flavor could not be found.');
  });

  test('returns 404 when the flavor is archived', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store, { status: 'archived' });
    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 404);
    assert.equal(res.body.error, 'This flavor could not be found.');
  });

  test('returns {review: null} when the member has no review', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.review, null);
  });

  test('returns the own review when it exists', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: member.id, rating: 5, text: 'Nice' });

    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.review, { id: review.id, rating: 5, text: 'Nice', status: 'visible' });
  });

  test('returns the hidden own review with its hidden status', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    makeReview(app.store, { flavorId: flavor.id, memberId: member.id, status: 'hidden' });

    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.review.status, 'hidden');
  });

  test('returns {review: null} when the only review is removed', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    makeReview(app.store, { flavorId: flavor.id, memberId: member.id, status: 'removed' });

    const res = await app.inject('GET', `/api/flavors/${flavor.id}/my-review`, undefined, authHeaders(token));
    assert.equal(res.status, 200);
    assert.equal(res.body.review, null);
  });
});

// ---------------------------------------------------------------------------
// Flavor rating recalculation (depends on mf-TASK-002's GET /api/flavors/:id)
// ---------------------------------------------------------------------------

describe('flavor rating recalculation', () => {
  test('creating a review updates the flavor avgRating and reviewCount (AC-006.1)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);

    const before = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(before.body.avgRating, null);
    assert.equal(before.body.reviewCount, 0);

    const postRes = await app.inject('POST', `/api/flavors/${flavor.id}/reviews`, { rating: 5, text: 'Great' }, authHeaders(token));
    assert.equal(postRes.status, 201);

    const after = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(after.body.avgRating, 5);
    assert.equal(after.body.reviewCount, 1);
  });

  test('editing own review recalculates the flavor avgRating (AC-007.1)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: member.id, rating: 2 });

    const before = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(before.body.avgRating, 2);

    const patchRes = await app.inject('PATCH', `/api/reviews/${review.id}`, { rating: 4 }, authHeaders(token));
    assert.equal(patchRes.status, 200);

    const after = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(after.body.avgRating, 4);
  });

  test('deleting own review removes it from the flavor avgRating and reviewCount (AC-007.2)', async () => {
    const app = await makeApp();
    const member = makeMember(app.store);
    const token = makeSession(app.store, member.id);
    const flavor = makeFlavor(app.store);
    const review = makeReview(app.store, { flavorId: flavor.id, memberId: member.id, rating: 3 });

    const before = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(before.body.reviewCount, 1);

    const delRes = await app.inject('DELETE', `/api/reviews/${review.id}`, undefined, authHeaders(token));
    assert.equal(delRes.status, 200);

    const after = await app.inject('GET', `/api/flavors/${flavor.id}`);
    assert.equal(after.body.avgRating, null);
    assert.equal(after.body.reviewCount, 0);
  });
});

// ---------------------------------------------------------------------------
// UI pure exports: public/features/reviews.js
// ---------------------------------------------------------------------------

describe('formatCharCount', () => {
  test('returns the full remaining count for an empty string', () => {
    assert.equal(formatCharCount(''), '2000 characters remaining');
  });

  test('subtracts the text length for non-empty text', () => {
    assert.equal(formatCharCount('abc'), '1997 characters remaining');
  });

  test('treats null/undefined as empty text', () => {
    assert.equal(formatCharCount(undefined), '2000 characters remaining');
    assert.equal(formatCharCount(null), '2000 characters remaining');
  });
});

describe('renderFlavorPicker', () => {
  test('contains a search input bound to the current query', () => {
    const html = renderFlavorPicker({ q: 'choc', results: [] });
    assert.match(html, /<input[^>]*id="flavor-search-input"/);
    assert.match(html, /name="q"/);
    assert.ok(html.includes('value="choc"'));
  });

  test('lists each result with a data-flavor-id and its name', () => {
    const html = renderFlavorPicker({ q: 'van', results: [{ id: 'f1', name: 'Vanilla Bean' }] });
    assert.ok(html.includes('data-flavor-id="f1"'));
    assert.ok(html.includes('Vanilla Bean'));
  });

  test('shows a no-results message when the query has no matches', () => {
    const html = renderFlavorPicker({ q: 'xyz', results: [] });
    assert.ok(html.includes('No flavors match your search.'));
  });

  test('does not show the no-results message for an empty query with no results yet', () => {
    const html = renderFlavorPicker({ q: '', results: [] });
    assert.ok(!html.includes('No flavors match your search.'));
  });
});

describe('renderSubmitForm', () => {
  test('contains the form id, star radios, textarea and submit control', () => {
    const html = renderSubmitForm({});
    assert.ok(html.includes('id="review-form"'));
    for (let i = 1; i <= 5; i += 1) {
      assert.ok(html.includes(`<input type="radio" name="rating" value="${i}"`), `missing rating radio ${i}`);
    }
    assert.ok(html.includes('<textarea name="text" maxlength="2000"'));
    assert.ok(html.includes('id="char-count"'));
    assert.ok(html.includes(formatCharCount('')));
    assert.ok(html.includes('Submit Review'));
  });

  test('shows a rating error when provided', () => {
    const html = renderSubmitForm({ errors: { rating: 'Rating must be between 1 and 5 stars.' } });
    assert.ok(html.includes('Rating must be between 1 and 5 stars.'));
  });

  test('shows a text error when provided', () => {
    const html = renderSubmitForm({ errors: { text: 'Review text must be 2000 characters or fewer.' } });
    assert.ok(html.includes('Review text must be 2000 characters or fewer.'));
  });
});

describe('renderEditForm', () => {
  test('marks the radio matching the current rating as checked', () => {
    const html = renderEditForm({ rating: 3, text: 'hello' }, {});
    const checkedTag = extractInputTag(html, 3);
    assert.ok(checkedTag.includes('checked'), 'expected the value=3 radio to carry checked');
    for (const other of [1, 2, 4, 5]) {
      const tag = extractInputTag(html, other);
      assert.ok(!tag.includes('checked'), `expected value=${other} radio to not carry checked`);
    }
  });

  test('pre-fills the textarea and char count with the current text', () => {
    const html = renderEditForm({ rating: 3, text: 'hello' }, {});
    assert.ok(html.includes('<textarea name="text"'));
    assert.ok(html.includes('hello'));
    assert.ok(html.includes('id="char-count"'));
    assert.ok(html.includes(formatCharCount('hello')));
  });

  test('contains Save submit and a Cancel control', () => {
    const html = renderEditForm({ rating: 3, text: 'hello' }, {});
    assert.ok(html.includes('id="edit-review-form"'));
    assert.ok(html.includes('Save'));
    assert.ok(html.includes('data-action="cancel"'));
    assert.ok(html.includes('Cancel'));
  });

  test('shows rating/text errors when provided', () => {
    const html = renderEditForm({ rating: 3, text: 'hello' }, { errors: { rating: 'Rating must be between 1 and 5 stars.', text: 'Review text must be 2000 characters or fewer.' } });
    assert.ok(html.includes('Rating must be between 1 and 5 stars.'));
    assert.ok(html.includes('Review text must be 2000 characters or fewer.'));
  });
});

describe('renderReviewItem', () => {
  test('contains the author, rating and text', () => {
    const html = renderReviewItem({ id: 'r1', authorDisplayName: 'Alice', rating: 4, text: 'Great flavor', status: 'visible', canEdit: false });
    assert.ok(html.includes('Alice'));
    assert.ok(html.includes('4 ★'));
    assert.ok(html.includes('Great flavor'));
  });

  test('does not show edit/delete controls when canEdit is false (AC-007.3)', () => {
    const html = renderReviewItem({ id: 'r1', authorDisplayName: 'Bob', rating: 2, text: 'meh', status: 'visible', canEdit: false });
    assert.ok(!html.includes('data-action="edit"'));
    assert.ok(!html.includes('data-action="delete"'));
  });

  test('does not show edit/delete controls when canEdit is absent (AC-007.3)', () => {
    const html = renderReviewItem({ id: 'r1', authorDisplayName: 'Bob', rating: 2, text: 'meh', status: 'visible' });
    assert.ok(!html.includes('data-action="edit"'));
    assert.ok(!html.includes('data-action="delete"'));
  });

  test('shows edit/delete controls when canEdit is true', () => {
    const html = renderReviewItem({ id: 'r1', authorDisplayName: 'Carol', rating: 5, text: 'Love it', status: 'visible', canEdit: true });
    assert.ok(html.includes('data-action="edit" data-review-id="r1"'));
    assert.ok(html.includes('Edit'));
    assert.ok(html.includes('data-action="delete" data-review-id="r1"'));
    assert.ok(html.includes('Delete'));
  });
});

describe('renderMyReviewsPanel', () => {
  test('shows the flavor picker when no flavor has been picked yet', () => {
    const html = renderMyReviewsPanel({ isSignedIn: true, flavor: null, ownReview: null });
    assert.ok(html.includes('id="flavor-search-input"'));
  });

  test('renders the flavor name and its reviews', () => {
    const flavor = {
      id: 'f1',
      name: 'Vanilla Bean',
      description: 'Classic',
      avgRating: 4,
      reviewCount: 1,
      reviews: [{ id: 'r1', authorDisplayName: 'Dave', rating: 4, text: 'Nice', status: 'visible', canEdit: false }],
    };
    const html = renderMyReviewsPanel({ isSignedIn: true, flavor, ownReview: { review: null } });
    assert.ok(html.includes('Vanilla Bean'));
    assert.ok(html.includes('Dave'));
    assert.ok(html.includes('Nice'));
  });

  test('shows a signed-out message and no submit form when not signed in', () => {
    const flavor = { id: 'f1', name: 'Vanilla Bean', description: 'Classic', avgRating: null, reviewCount: 0, reviews: [] };
    const html = renderMyReviewsPanel({ isSignedIn: false, flavor, ownReview: null });
    assert.ok(html.includes('You must be signed in to leave a review.'));
    assert.ok(!html.includes('id="review-form"'));
  });

  test("shows a locked message and no forms when the member's own review is hidden", () => {
    const flavor = {
      id: 'f1',
      name: 'Vanilla Bean',
      description: 'Classic',
      avgRating: null,
      reviewCount: 0,
      reviews: [{ id: 'r1', authorDisplayName: 'Me', rating: 3, text: 'x', status: 'hidden', canEdit: false }],
    };
    const ownReview = { review: { id: 'r1', rating: 3, text: 'x', status: 'hidden' } };
    const html = renderMyReviewsPanel({ isSignedIn: true, flavor, ownReview });
    assert.ok(html.includes("Your review is locked while it's under review by staff."));
    assert.ok(!html.includes('id="review-form"'));
    assert.ok(!html.includes('id="edit-review-form"'));
  });

  test('shows the submit form when signed in and the member has no review yet', () => {
    const flavor = { id: 'f1', name: 'Vanilla Bean', description: 'Classic', avgRating: null, reviewCount: 0, reviews: [] };
    const html = renderMyReviewsPanel({ isSignedIn: true, flavor, ownReview: { review: null } });
    assert.ok(html.includes('id="review-form"'));
  });
});

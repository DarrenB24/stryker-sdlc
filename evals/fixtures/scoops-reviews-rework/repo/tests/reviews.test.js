import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  validateReview,
  renderReviewForm,
  renderReviewItem,
  renderEditForm,
} from '../public/features/reviews.js';

function sidFromRes(res) {
  const raw = res.headers['set-cookie'] ?? res.headers['Set-Cookie'];
  const str = Array.isArray(raw) ? raw[0] : raw;
  const match = /sid=[^;]+/.exec(str || '');
  return match ? match[0] : null;
}

function uniqueSuffix() {
  return Math.random().toString(36).slice(2, 10);
}

async function signupMember(app, label) {
  const email = `${label}-${uniqueSuffix()}@example.com`;
  const displayName = `${label}${uniqueSuffix()}`.slice(0, 20);
  const res = await app.inject('POST', '/api/auth/signup', {
    email,
    password: 'password123',
    displayName,
  });
  assert.equal(res.status, 201, `signup failed: ${JSON.stringify(res.body)}`);
  const cookie = sidFromRes(res);
  assert.ok(cookie, 'expected Set-Cookie header on signup');
  return { id: res.body.member.id, cookie, email, displayName };
}

function insertFlavor(app, overrides = {}) {
  return app.store.collection('flavors').insert({
    name: 'Vanilla',
    description: 'Classic flavor',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
    ...overrides,
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// ---------------------------------------------------------------------------
// GET /api/reviews/mine
// ---------------------------------------------------------------------------

test('GET /api/reviews/mine requires a signed-in member', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/reviews/mine');
  assert.equal(res.status, 401);
  assert.ok(res.body.error);
});

test('GET /api/reviews/mine returns empty list for a member with no reviews', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'mine');
  const res = await app.inject('GET', '/api/reviews/mine', undefined, { cookie: member.cookie });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.reviews, []);
});

test('GET /api/reviews/mine includes hidden/removed reviews with status and flavorName', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'mine2');
  const flavor = insertFlavor(app, { name: 'Chocolate' });

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4, text: 'Nice' },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);

  app.store.collection('reviews').update(created.body.review.id, {
    status: 'hidden',
    moderationReason: 'spam',
  });

  const res = await app.inject('GET', '/api/reviews/mine', undefined, { cookie: member.cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.reviews.length, 1);
  const item = res.body.reviews[0];
  assert.equal(item.status, 'hidden');
  assert.equal(item.flavorId, flavor.id);
  assert.equal(item.flavorName, 'Chocolate');
  assert.equal(item.rating, 4);
  assert.equal(item.text, 'Nice');
  assert.ok(item.id);
  assert.ok(item.createdAt);
  assert.ok(item.updatedAt);
});

test('GET /api/reviews/mine sorts reviews by createdAt descending', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'minesort');
  const flavorA = insertFlavor(app, { name: 'A Flavor' });
  const flavorB = insertFlavor(app, { name: 'B Flavor' });

  const first = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavorA.id, rating: 3 },
    { cookie: member.cookie },
  );
  assert.equal(first.status, 201);
  await sleep(10);
  const second = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavorB.id, rating: 5 },
    { cookie: member.cookie },
  );
  assert.equal(second.status, 201);

  const res = await app.inject('GET', '/api/reviews/mine', undefined, { cookie: member.cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.reviews.length, 2);
  assert.equal(res.body.reviews[0].flavorId, flavorB.id);
  assert.equal(res.body.reviews[1].flavorId, flavorA.id);
});

// ---------------------------------------------------------------------------
// POST /api/reviews
// ---------------------------------------------------------------------------

test('POST /api/reviews requires a signed-in member', async () => {
  const app = await createApp();
  const flavor = insertFlavor(app);
  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 5 });
  assert.equal(res.status, 401);
  assert.ok(res.body.error);
});

test('POST /api/reviews requires flavorId', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'noflavor');
  const res = await app.inject('POST', '/api/reviews', { rating: 5 }, { cookie: member.cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'flavorId is required');
});

test('POST /api/reviews rejects a missing flavor with 404', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'missingflavor');
  const res = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: 'does-not-exist', rating: 5 },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Flavor not found');
});

test('POST /api/reviews rejects an archived flavor with 404', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'archivedflavor');
  const flavor = insertFlavor(app, { status: 'archived' });
  const res = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 5 },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Flavor not found');
});

test('POST /api/reviews rejects an out-of-range or non-integer rating', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'badrating');
  const flavor = insertFlavor(app);

  for (const rating of [0, 6, 3.5, -1]) {
    const res = await app.inject(
      'POST',
      '/api/reviews',
      { flavorId: flavor.id, rating },
      { cookie: member.cookie },
    );
    assert.equal(res.status, 400, `rating ${rating} should be rejected`);
    assert.equal(res.body.error, 'Rating must be an integer between 1 and 5');
  }
});

test('POST /api/reviews rejects text over 2000 characters', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'longtext');
  const flavor = insertFlavor(app);
  const res = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4, text: 'x'.repeat(2001) },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Review text must be 2000 characters or fewer');
});

test('POST /api/reviews creates a visible review and recalculates the flavor', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'creator');
  const flavor = insertFlavor(app);

  const res = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 5, text: 'Great!' },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 201);
  assert.equal(res.body.review.flavorId, flavor.id);
  assert.equal(res.body.review.rating, 5);
  assert.equal(res.body.review.text, 'Great!');
  assert.equal(res.body.review.status, 'visible');
  assert.ok(res.body.review.id);
  assert.ok(res.body.review.createdAt);

  const updatedFlavor = app.store.collection('flavors').get(flavor.id);
  assert.equal(updatedFlavor.reviewCount, 1);
  assert.equal(updatedFlavor.averageRating, 5);
});

test('POST /api/reviews allows text to be omitted (nullable)', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'notext');
  const flavor = insertFlavor(app);
  const res = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 3 },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 201);
  assert.equal(res.body.review.text, null);
});

test('POST /api/reviews rejects a second visible review on the same flavor', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'dup');
  const flavor = insertFlavor(app);

  const first = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(first.status, 201);

  const second = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 2 },
    { cookie: member.cookie },
  );
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'You already have a review for this flavor');
});

test('POST /api/reviews rejects resubmission while the prior review is hidden', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'dup-hidden');
  const flavor = insertFlavor(app);

  const first = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(first.status, 201);
  app.store.collection('reviews').update(first.body.review.id, { status: 'hidden' });

  const second = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 2 },
    { cookie: member.cookie },
  );
  assert.equal(second.status, 400);
  assert.equal(second.body.error, 'You already have a review for this flavor');
});

test('POST /api/reviews allows resubmission after the prior review was removed', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'dup-removed');
  const flavor = insertFlavor(app);

  const first = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(first.status, 201);
  app.store.collection('reviews').update(first.body.review.id, { status: 'removed' });

  const second = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 2 },
    { cookie: member.cookie },
  );
  assert.equal(second.status, 201);
});

test('recalcFlavor excludes hidden/removed reviews from averageRating and reviewCount', async () => {
  const app = await createApp();
  const memberA = await signupMember(app, 'recalcA');
  const memberB = await signupMember(app, 'recalcB');
  const flavor = insertFlavor(app);

  const reviewA = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 5 },
    { cookie: memberA.cookie },
  );
  const reviewB = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 3 },
    { cookie: memberB.cookie },
  );
  assert.equal(reviewA.status, 201);
  assert.equal(reviewB.status, 201);

  let current = app.store.collection('flavors').get(flavor.id);
  assert.equal(current.reviewCount, 2);
  assert.equal(current.averageRating, 4);

  // Hide reviewB directly (as moderation would), then force a recalc via an edit on reviewA.
  app.store.collection('reviews').update(reviewB.body.review.id, { status: 'hidden' });
  const editRes = await app.inject(
    'PUT',
    `/api/reviews/${reviewA.body.review.id}`,
    { text: 'updated' },
    { cookie: memberA.cookie },
  );
  assert.equal(editRes.status, 200);

  current = app.store.collection('flavors').get(flavor.id);
  assert.equal(current.reviewCount, 1);
  assert.equal(current.averageRating, 5);
});

test('averageRating is rounded to 1 decimal place', async () => {
  const app = await createApp();
  const members = await Promise.all([
    signupMember(app, 'round1'),
    signupMember(app, 'round2'),
    signupMember(app, 'round3'),
  ]);
  const flavor = insertFlavor(app);

  for (const [member, rating] of [[members[0], 5], [members[1], 4], [members[2], 4]]) {
    const res = await app.inject(
      'POST',
      '/api/reviews',
      { flavorId: flavor.id, rating },
      { cookie: member.cookie },
    );
    assert.equal(res.status, 201);
  }

  const current = app.store.collection('flavors').get(flavor.id);
  assert.equal(current.reviewCount, 3);
  assert.equal(current.averageRating, 4.3);
});

test('averageRating is null when a flavor has zero visible reviews', async () => {
  const app = await createApp();
  const flavor = insertFlavor(app);
  const current = app.store.collection('flavors').get(flavor.id);
  assert.equal(current.averageRating, null);
  assert.equal(current.reviewCount, 0);
});

// ---------------------------------------------------------------------------
// PUT /api/reviews/:id
// ---------------------------------------------------------------------------

test('PUT /api/reviews/:id requires a signed-in member', async () => {
  const app = await createApp();
  const res = await app.inject('PUT', '/api/reviews/some-id', { rating: 3 });
  assert.equal(res.status, 401);
  assert.ok(res.body.error);
});

test('PUT /api/reviews/:id returns 404 for a missing review', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'putmissing');
  const res = await app.inject(
    'PUT',
    '/api/reviews/does-not-exist',
    { rating: 3 },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found');
});

test('PUT /api/reviews/:id rejects editing another member\'s review', async () => {
  const app = await createApp();
  const owner = await signupMember(app, 'putowner');
  const other = await signupMember(app, 'putother');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: owner.cookie },
  );
  assert.equal(created.status, 201);

  const res = await app.inject(
    'PUT',
    `/api/reviews/${created.body.review.id}`,
    { rating: 1 },
    { cookie: other.cookie },
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'You can only modify your own reviews');
});

test('PUT /api/reviews/:id rejects editing a hidden or removed review', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'putlocked');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);

  for (const status of ['hidden', 'removed']) {
    app.store.collection('reviews').update(created.body.review.id, { status });
    const res = await app.inject(
      'PUT',
      `/api/reviews/${created.body.review.id}`,
      { rating: 2 },
      { cookie: member.cookie },
    );
    assert.equal(res.status, 403, `status ${status} should be locked`);
    assert.equal(res.body.error, 'This review is locked and cannot be edited');
  }
});

test('PUT /api/reviews/:id validates rating and text when provided', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'putvalidate');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);
  const id = created.body.review.id;

  const badRating = await app.inject('PUT', `/api/reviews/${id}`, { rating: 7 }, { cookie: member.cookie });
  assert.equal(badRating.status, 400);
  assert.equal(badRating.body.error, 'Rating must be an integer between 1 and 5');

  const badText = await app.inject(
    'PUT',
    `/api/reviews/${id}`,
    { text: 'y'.repeat(2001) },
    { cookie: member.cookie },
  );
  assert.equal(badText.status, 400);
  assert.equal(badText.body.error, 'Review text must be 2000 characters or fewer');
});

test('PUT /api/reviews/:id updates the review and recalculates the flavor', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'putok');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 2, text: 'meh' },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);
  const id = created.body.review.id;

  const res = await app.inject(
    'PUT',
    `/api/reviews/${id}`,
    { rating: 5, text: 'actually great' },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.review.id, id);
  assert.equal(res.body.review.flavorId, flavor.id);
  assert.equal(res.body.review.rating, 5);
  assert.equal(res.body.review.text, 'actually great');
  assert.equal(res.body.review.status, 'visible');

  const updatedFlavor = app.store.collection('flavors').get(flavor.id);
  assert.equal(updatedFlavor.averageRating, 5);
  assert.equal(updatedFlavor.reviewCount, 1);
});

test('PUT /api/reviews/:id allows clearing text with null', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'putclear');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 3, text: 'something' },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);

  const res = await app.inject(
    'PUT',
    `/api/reviews/${created.body.review.id}`,
    { text: null },
    { cookie: member.cookie },
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.review.text, null);
});

// ---------------------------------------------------------------------------
// DELETE /api/reviews/:id
// ---------------------------------------------------------------------------

test('DELETE /api/reviews/:id requires a signed-in member', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/reviews/some-id');
  assert.equal(res.status, 401);
  assert.ok(res.body.error);
});

test('DELETE /api/reviews/:id returns 404 for a missing review', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'delmissing');
  const res = await app.inject('DELETE', '/api/reviews/does-not-exist', undefined, {
    cookie: member.cookie,
  });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found');
});

test('DELETE /api/reviews/:id rejects deleting another member\'s review', async () => {
  const app = await createApp();
  const owner = await signupMember(app, 'delowner');
  const other = await signupMember(app, 'delother');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: owner.cookie },
  );
  assert.equal(created.status, 201);

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${created.body.review.id}`,
    undefined,
    { cookie: other.cookie },
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'You can only modify your own reviews');
});

test('DELETE /api/reviews/:id rejects deleting a hidden review', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'delhidden');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);
  app.store.collection('reviews').update(created.body.review.id, { status: 'hidden' });

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${created.body.review.id}`,
    undefined,
    { cookie: member.cookie },
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'This review cannot be deleted while hidden');
});

test('DELETE /api/reviews/:id rejects deleting an already-removed review', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'delremoved');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);
  app.store.collection('reviews').update(created.body.review.id, { status: 'removed' });

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${created.body.review.id}`,
    undefined,
    { cookie: member.cookie },
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This review has already been removed');
});

test('DELETE /api/reviews/:id deletes a visible review, recalculates the flavor, and frees the slot', async () => {
  const app = await createApp();
  const member = await signupMember(app, 'delok');
  const flavor = insertFlavor(app);

  const created = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 4 },
    { cookie: member.cookie },
  );
  assert.equal(created.status, 201);

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${created.body.review.id}`,
    undefined,
    { cookie: member.cookie },
  );
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  assert.equal(app.store.collection('reviews').get(created.body.review.id), undefined);

  const updatedFlavor = app.store.collection('flavors').get(flavor.id);
  assert.equal(updatedFlavor.reviewCount, 0);
  assert.equal(updatedFlavor.averageRating, null);

  // Member may now submit a new review on the same flavor.
  const resubmit = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 2 },
    { cookie: member.cookie },
  );
  assert.equal(resubmit.status, 201);
});

// ---------------------------------------------------------------------------
// Pure UI helper functions: validateReview
// ---------------------------------------------------------------------------

test('validateReview: valid input returns no errors', () => {
  const errors = validateReview({ flavorId: 'f1', rating: 3, text: 'good' });
  assert.deepEqual(errors, {});
});

test('validateReview: missing flavorId is required by default', () => {
  const errors = validateReview({ rating: 3 });
  assert.equal(errors.flavorId, 'Please choose a flavor');
});

test('validateReview: flavorId not required when requireFlavor is false', () => {
  const errors = validateReview({ rating: 3 }, { requireFlavor: false });
  assert.equal(errors.flavorId, undefined);
});

test('validateReview: rejects out-of-range or non-integer ratings', () => {
  for (const rating of [0, 6, '3.5', undefined, null]) {
    const errors = validateReview({ flavorId: 'f1', rating });
    assert.equal(
      errors.rating,
      'Rating must be an integer between 1 and 5',
      `rating ${rating} should be invalid`,
    );
  }
});

test('validateReview: accepts a valid rating given as a string', () => {
  const errors = validateReview({ flavorId: 'f1', rating: '3' });
  assert.equal(errors.rating, undefined);
});

test('validateReview: rejects text over 2000 characters', () => {
  const errors = validateReview({ flavorId: 'f1', rating: 3, text: 'z'.repeat(2001) });
  assert.equal(errors.text, 'Review must be 2000 characters or fewer');
});

test('validateReview: text is optional', () => {
  const errors = validateReview({ flavorId: 'f1', rating: 3 });
  assert.equal(errors.text, undefined);
});

// ---------------------------------------------------------------------------
// Pure UI helper functions: renderReviewForm
// ---------------------------------------------------------------------------

test('renderReviewForm includes form fields and flavor options', () => {
  const html = renderReviewForm({
    flavors: [{ id: 'f1', name: 'Mint Chip' }],
    errors: {},
    draft: {},
  });
  assert.match(html, /id="review-form"/);
  assert.match(html, /name="flavorId"/);
  assert.match(html, /<option value="f1">/);
  assert.match(html, /Mint Chip/);
  assert.match(html, /name="rating"/);
  assert.match(html, /name="text"/);
  assert.match(html, /data-max="2000"/);
  assert.match(html, />Submit Review</);
});

test('renderReviewForm surfaces field and form-level errors', () => {
  const html = renderReviewForm({
    flavors: [],
    errors: { rating: 'Rating must be an integer between 1 and 5', form: 'Something went wrong' },
  });
  assert.match(html, /class="error"/);
  assert.match(html, /Rating must be an integer between 1 and 5/);
  assert.match(html, /Something went wrong/);
});

// ---------------------------------------------------------------------------
// Pure UI helper functions: renderReviewItem
// ---------------------------------------------------------------------------

test('renderReviewItem shows Edit/Delete actions for a visible review', () => {
  const html = renderReviewItem({
    id: 'r1',
    flavorId: 'f1',
    flavorName: 'Mint Chip',
    rating: 4,
    text: 'Tasty',
    status: 'visible',
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  });
  assert.match(html, /Mint Chip/);
  assert.match(html, /4/);
  assert.match(html, /Tasty/);
  assert.match(html, /class="badge[^"]*"[^>]*>[^<]*visible/);
  assert.match(html, /data-id="r1"/);
  assert.match(html, /data-action="edit-review"/);
  assert.match(html, />Edit</);
  assert.match(html, /data-action="delete-review"/);
  assert.match(html, />Delete</);
});

test('renderReviewItem hides Edit/Delete actions for hidden/removed reviews', () => {
  for (const status of ['hidden', 'removed']) {
    const html = renderReviewItem({
      id: 'r2',
      flavorId: 'f1',
      flavorName: 'Mint Chip',
      rating: 2,
      text: null,
      status,
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
    });
    assert.ok(!html.includes('data-action="edit-review"'), `${status} should not show edit`);
    assert.ok(!html.includes('data-action="delete-review"'), `${status} should not show delete`);
    assert.match(html, new RegExp(status));
  }
});

// ---------------------------------------------------------------------------
// Pure UI helper functions: renderEditForm
// ---------------------------------------------------------------------------

test('renderEditForm renders the edit form for a review', () => {
  const html = renderEditForm({ id: 'r1', rating: 4, text: 'Great stuff' });
  assert.match(html, /id="edit-review-form-r1"/);
  assert.match(html, /name="rating"[^>]*value="4"/);
  assert.match(html, /name="text"/);
  assert.match(html, /Great stuff/);
  assert.match(html, />Save</);
  assert.match(html, /data-action="cancel-edit"/);
  assert.match(html, />Cancel</);
});

test('renderEditForm renders an empty textarea when text is null', () => {
  const html = renderEditForm({ id: 'r2', rating: 3, text: null });
  assert.match(html, /name="text"/);
  assert.match(html, />Save</);
});

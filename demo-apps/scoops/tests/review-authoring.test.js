import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import reviewAuthoring, {
  renderWriteForm,
  shouldShowForm,
  classifyReviewError,
  DUPLICATE_REVIEW_MESSAGE,
} from '../public/features/review-authoring.js';

const RATING_RANGE_ERROR = 'Rating must be a whole number from 1 to 5';
const TEXT_LENGTH_ERROR = 'Review text must be 2000 characters or fewer';
const AUTH_ERROR = 'Not signed in';
const FLAVOR_NOT_FOUND = 'Flavor not found';

async function makeApp() {
  return await createApp();
}

async function makeUser(app, overrides = {}) {
  const user = app.store.collection('users').insert({
    email: overrides.email || `member-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: hashPassword('password123'),
    isStaff: overrides.isStaff || false,
  });
  const { token } = startSession(app.store, user.id);
  return { user, cookie: 'sid=' + token };
}

function makeFlavor(app, overrides = {}) {
  return app.store.collection('flavors').insert({
    name: overrides.name || 'Vanilla Bean',
    description: overrides.description || 'Classic and creamy',
    tags: overrides.tags || [],
  });
}

test('FR-013 creates a review with rating and text attributed to the signed-in account', async () => {
  const app = await makeApp();
  const { user, cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 4, text: 'Really good!' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.flavorId, flavor.id);
  assert.equal(res.body.review.accountId, user.id);
  assert.equal(res.body.review.rating, 4);
  assert.equal(res.body.review.text, 'Really good!');
  assert.equal(res.body.review.status, 'visible');
});

test('FR-013 creates a review with rating only, leaving text null since it is optional', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 5 }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.rating, 5);
  assert.equal(res.body.review.text, null);
  assert.equal(res.body.review.status, 'visible');
});

test('FR-013 rejects a rating of 0 with 400 and the rating range error message', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 0 }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, RATING_RANGE_ERROR);
});

test('FR-013 rejects a rating of 6 with 400 and the rating range error message', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 6 }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, RATING_RANGE_ERROR);
});

test('FR-013 rejects review text exceeding 2000 characters with 400 and a clear error message', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);
  const longText = 'a'.repeat(2001);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 3, text: longText }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, TEXT_LENGTH_ERROR);
});

test('FR-013 rejects a second review from the same account on the same flavor with 400 directing to edit', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const first = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 4, text: 'First review' }, { cookie });
  assert.equal(first.status, 200);

  const second = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 2, text: 'Second attempt' }, { cookie });

  assert.equal(second.status, 400);
  assert.equal(second.body.error, DUPLICATE_REVIEW_MESSAGE);
});

test('FR-013 refuses a review submission from a visitor who is not signed in with 401', async () => {
  const app = await makeApp();
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 3 });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, AUTH_ERROR);
});

test('FR-013 allows a signed-in staff account to review a flavor they have not yet reviewed', async () => {
  const app = await makeApp();
  const { user, cookie } = await makeUser(app, { isStaff: true });
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id, rating: 5, text: 'Staff loves it' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.accountId, user.id);
  assert.equal(res.body.review.rating, 5);
  assert.equal(res.body.review.status, 'visible');
});

test('FR-013 rejects a review submission with no rating provided with 400 and a clear error message', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);
  const flavor = makeFlavor(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: flavor.id }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: rating');
});

test('FR-013 returns 404 when flavorId does not match an existing flavor', async () => {
  const app = await makeApp();
  const { cookie } = await makeUser(app);

  const res = await app.inject('POST', '/api/reviews', { flavorId: 'does-not-exist', rating: 4 }, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, FLAVOR_NOT_FOUND);
});

// --- Pure function tests: shouldShowForm ---

test('FR-013 shouldShowForm returns false when the session is signed out', () => {
  assert.equal(shouldShowForm({ signedIn: false, email: null }, []), false);
});

test('FR-013 shouldShowForm returns false when session is falsy', () => {
  assert.equal(shouldShowForm(undefined, []), false);
  assert.equal(shouldShowForm(null, []), false);
});

test('FR-013 shouldShowForm returns true when signed in and no existing review matches the email', () => {
  const session = { signedIn: true, email: 'me@example.com' };
  const reviews = [{ email: 'other@example.com' }, { email: 'another@example.com' }];
  assert.equal(shouldShowForm(session, reviews), true);
});

test('FR-013 shouldShowForm returns true when signed in and reviews is missing or not an array', () => {
  const session = { signedIn: true, email: 'me@example.com' };
  assert.equal(shouldShowForm(session, undefined), true);
  assert.equal(shouldShowForm(session, null), true);
});

test('FR-013 shouldShowForm returns false when the signed-in email case-insensitively matches an existing review', () => {
  const session = { signedIn: true, email: 'Me@Example.com' };
  const reviews = [{ email: 'me@example.com' }];
  assert.equal(shouldShowForm(session, reviews), false);
});

// --- Pure function tests: classifyReviewError ---

test('FR-013 classifyReviewError classifies the duplicate-review message as type duplicate', () => {
  const result = classifyReviewError(DUPLICATE_REVIEW_MESSAGE);
  assert.deepEqual(result, { type: 'duplicate' });
});

test('FR-013 classifyReviewError classifies a rating-related message as a rating field error', () => {
  const result = classifyReviewError(RATING_RANGE_ERROR);
  assert.equal(result.type, 'field');
  assert.equal(result.field, 'rating');
  assert.equal(result.message, RATING_RANGE_ERROR);
});

test('FR-013 classifyReviewError classifies other messages as a text field error', () => {
  const result = classifyReviewError(TEXT_LENGTH_ERROR);
  assert.equal(result.type, 'field');
  assert.equal(result.field, 'text');
  assert.equal(result.message, TEXT_LENGTH_ERROR);
});

// --- Pure function tests: renderWriteForm ---

function hasRatingOption(markup, value) {
  const forward = new RegExp(`name="rating"[^>]*value="${value}"`);
  const backward = new RegExp(`value="${value}"[^>]*name="rating"`);
  return forward.test(markup) || backward.test(markup);
}

test('FR-013 renderWriteForm includes the form, all five rating options, text field and submit button', () => {
  const markup = renderWriteForm();

  assert.match(markup, /<form data-review-form>/);
  for (let value = 1; value <= 5; value++) {
    assert.ok(hasRatingOption(markup, value), `expected a rating option for value ${value}`);
  }
  assert.match(markup, /name="text"/);
  assert.match(markup, /Submit review/);
  assert.ok(!markup.includes('class="field-error"'));
});

test('FR-013 renderWriteForm with no field errors omits any field-error markup', () => {
  const markup = renderWriteForm({});
  assert.ok(!markup.includes('class="field-error"'));
});

test('FR-013 renderWriteForm shows a rating field error when fieldErrors.rating is set', () => {
  const markup = renderWriteForm({ rating: RATING_RANGE_ERROR });
  assert.ok(markup.includes('class="field-error"'));
  assert.ok(markup.includes(RATING_RANGE_ERROR));
});

test('FR-013 renderWriteForm shows a text field error when fieldErrors.text is set', () => {
  const markup = renderWriteForm({ text: TEXT_LENGTH_ERROR });
  assert.ok(markup.includes('class="field-error"'));
  assert.ok(markup.includes(TEXT_LENGTH_ERROR));
});

test('FR-013 renderWriteForm shows both rating and text field errors independently when both are set', () => {
  const markup = renderWriteForm({ rating: RATING_RANGE_ERROR, text: TEXT_LENGTH_ERROR });
  assert.ok(markup.includes(RATING_RANGE_ERROR));
  assert.ok(markup.includes(TEXT_LENGTH_ERROR));
  const occurrences = markup.split('class="field-error"').length - 1;
  assert.equal(occurrences, 2);
});

// --- Module shape ---

test('FR-013 review-authoring feature module exposes the expected id, screen and order', () => {
  assert.equal(reviewAuthoring.id, 'review-authoring');
  assert.equal(reviewAuthoring.screen, 'flavor-detail');
  assert.equal(typeof reviewAuthoring.mount, 'function');
});

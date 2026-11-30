import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import reviewEditingFeature, {
  findOwnReview,
  renderEditForm,
  classifyEditError,
} from '../public/features/review-editing.js';

const REVIEW_NOT_FOUND = 'Review not found';
const FORBIDDEN_MESSAGE = 'Not authorized to edit this review';
const RATING_RANGE_ERROR = 'Rating must be a whole number from 1 to 5';
const TEXT_LENGTH_ERROR = 'Review text must be 2000 characters or fewer';

async function makeUser(app, { email, isStaff = false } = {}) {
  const user = app.store.collection('users').insert({
    email: email || `user-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: hashPassword('password123'),
    isStaff,
  });
  const { token } = startSession(app.store, user.id);
  return { user, cookie: 'sid=' + token };
}

function makeFlavor(app) {
  return app.store.collection('flavors').insert({
    name: 'Vanilla',
    description: 'Classic',
    tags: [],
  });
}

function makeReview(app, { flavorId, accountId, rating = 4, text = 'Good', status = 'visible' }) {
  return app.store.collection('reviews').insert({ flavorId, accountId, rating, text, status });
}

// --- Route tests ---

test('FR-014 author edits own review rating and text -> 200 with updated fields and updatedAt changed', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user, cookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: user.id, rating: 3, text: 'Ok' });

  await new Promise((resolve) => setTimeout(resolve, 5));

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 5, text: 'Amazing' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.rating, 5);
  assert.equal(res.body.review.text, 'Amazing');
  assert.notEqual(res.body.review.updatedAt, review.updatedAt);
});

test('FR-014 edit attempt by someone who is neither author nor staff -> 403', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user: author } = await makeUser(app);
  const { cookie: otherCookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: author.id });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 2 }, { cookie: otherCookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, FORBIDDEN_MESSAGE);
});

test('FR-014 unauthenticated edit attempt (no cookie) -> 403', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user: author } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: author.id });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 2 }, {});

  assert.equal(res.status, 403);
  assert.equal(res.body.error, FORBIDDEN_MESSAGE);
});

test('FR-014 staff account editing another member\'s review -> 200', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user: author } = await makeUser(app);
  const { cookie: staffCookie } = await makeUser(app, { isStaff: true });
  const review = makeReview(app, { flavorId: flavor.id, accountId: author.id, rating: 1, text: 'Meh' });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 4 }, { cookie: staffCookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.rating, 4);
});

test('FR-014 edit with rating 0 -> 400 with RATING_RANGE_ERROR message', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user, cookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: user.id });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 0 }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, RATING_RANGE_ERROR);
});

test('FR-014 edit with rating 6 -> 400 with RATING_RANGE_ERROR message', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user, cookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: user.id });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 6 }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, RATING_RANGE_ERROR);
});

test('FR-014 edit with text of 2001 characters -> 400 with TEXT_LENGTH_ERROR message', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user, cookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: user.id });

  const longText = 'a'.repeat(2001);
  const res = await app.inject('PUT', '/api/reviews/' + review.id, { text: longText }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, TEXT_LENGTH_ERROR);
});

test('FR-014 editing a hidden review by its author -> 200 and status remains hidden', async () => {
  const app = await createApp();
  const flavor = makeFlavor(app);
  const { user, cookie } = await makeUser(app);
  const review = makeReview(app, { flavorId: flavor.id, accountId: user.id, rating: 2, text: 'Bad', status: 'hidden' });

  const res = await app.inject('PUT', '/api/reviews/' + review.id, { rating: 3, text: 'Updated' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.status, 'hidden');
  assert.equal(res.body.review.rating, 3);
  assert.equal(res.body.review.text, 'Updated');
});

test('FR-014 edit targeting an unknown review id -> 404 with REVIEW_NOT_FOUND message', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app);

  const res = await app.inject('PUT', '/api/reviews/does-not-exist', { rating: 3 }, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, REVIEW_NOT_FOUND);
});

// --- Pure function tests: findOwnReview ---

test('FR-016 findOwnReview returns undefined when the session is signed out', () => {
  const session = { signedIn: false, email: 'a@example.com' };
  const reviews = [{ authorEmail: 'a@example.com' }];

  assert.equal(findOwnReview(session, reviews), undefined);
});

test('FR-016 findOwnReview returns undefined when signed in but no review matches the email', () => {
  const session = { signedIn: true, email: 'a@example.com' };
  const reviews = [{ authorEmail: 'b@example.com' }];

  assert.equal(findOwnReview(session, reviews), undefined);
});

test('FR-016 findOwnReview returns the matching review case-insensitively when signed in', () => {
  const session = { signedIn: true, email: 'A@Example.com' };
  const target = { id: 'r1', authorEmail: 'a@example.com', rating: 4, text: 'Nice' };
  const reviews = [{ id: 'r2', authorEmail: 'other@example.com' }, target];

  assert.equal(findOwnReview(session, reviews), target);
});

test('FR-016 findOwnReview treats a missing/non-array reviews list as empty', () => {
  const session = { signedIn: true, email: 'a@example.com' };

  assert.equal(findOwnReview(session, undefined), undefined);
  assert.equal(findOwnReview(session, null), undefined);
});

// --- Pure function tests: classifyEditError ---

test('FR-014 classifyEditError classifies rating errors', () => {
  const result = classifyEditError(RATING_RANGE_ERROR);
  assert.deepEqual(result, { field: 'rating', message: RATING_RANGE_ERROR });
});

test('FR-014 classifyEditError classifies text errors', () => {
  const result = classifyEditError(TEXT_LENGTH_ERROR);
  assert.deepEqual(result, { field: 'text', message: TEXT_LENGTH_ERROR });
});

// --- Pure function tests: renderEditForm ---

function ratingRadioHasChecked(html, value) {
  const tagRe = /<input[^>]*name="rating"[^>]*>/g;
  let match;
  while ((match = tagRe.exec(html))) {
    if (match[0].includes(`value="${value}"`) && match[0].includes('checked')) {
      return true;
    }
  }
  return false;
}

test('FR-016 renderEditForm includes the edit form, all five rating options and the checked current rating', () => {
  const html = renderEditForm({ id: 'r1', rating: 3, text: 'Great stuff' });

  assert.ok(html.includes('<form data-review-edit-form>'));
  for (let i = 1; i <= 5; i++) {
    assert.ok(html.includes(`value="${i}"`));
  }
  const ratingNameCount = (html.match(/name="rating"/g) || []).length;
  assert.equal(ratingNameCount, 5);
  assert.ok(ratingRadioHasChecked(html, 3));
  assert.ok(html.includes('name="text"'));
  assert.ok(html.includes('Great stuff'));
  assert.ok(html.includes('Save changes'));
  assert.ok(html.includes('data-delete-review'));
  assert.ok(html.includes('Delete review'));
  assert.ok(!html.includes('class="field-error"'));
});

test('FR-016 renderEditForm renders null text as an empty string', () => {
  const html = renderEditForm({ id: 'r1', rating: 4, text: null });

  assert.ok(ratingRadioHasChecked(html, 4));
  assert.ok(html.includes('name="text"'));
});

test('FR-014 renderEditForm shows a field-error for rating when fieldErrors.rating is set', () => {
  const html = renderEditForm({ id: 'r1', rating: 2, text: 'x' }, { rating: RATING_RANGE_ERROR });

  assert.ok(html.includes('class="field-error"'));
  assert.ok(html.includes(RATING_RANGE_ERROR));
});

test('FR-014 renderEditForm shows a field-error for text when fieldErrors.text is set', () => {
  const html = renderEditForm({ id: 'r1', rating: 2, text: 'x' }, { text: TEXT_LENGTH_ERROR });

  assert.ok(html.includes('class="field-error"'));
  assert.ok(html.includes(TEXT_LENGTH_ERROR));
});

test('FR-014 renderEditForm shows no field-error markup when fieldErrors is absent', () => {
  const html = renderEditForm({ id: 'r1', rating: 2, text: 'x' });

  assert.ok(!html.includes('class="field-error"'));
});

// --- Feature module shape ---

test('FR-016 review-editing feature module exposes the expected id, screen and order', () => {
  assert.equal(reviewEditingFeature.id, 'review-editing');
  assert.equal(reviewEditingFeature.screen, 'flavor-detail');
  assert.equal(reviewEditingFeature.order, 21);
  assert.equal(typeof reviewEditingFeature.mount, 'function');
});

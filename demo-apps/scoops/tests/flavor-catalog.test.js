import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  renderAccountSummary,
  renderFilters,
  renderFlavorsTable,
} from '../public/features/flavor-catalog.js';

function insertFlavor(app, fields) {
  return app.store.collection('flavors').insert(fields);
}

function insertReview(app, flavorId, rating, status = 'visible', accountId = 'acct-1') {
  return app.store.collection('reviews').insert({
    flavorId,
    accountId,
    rating,
    text: 'review text',
    status,
  });
}

// ---------- API tests ----------

test('FR-005: each returned entry has name, description and tags', async () => {
  const app = await createApp();
  await insertFlavor(app, {
    name: 'Vanilla Bean',
    description: 'Classic vanilla',
    tags: ['classic', 'sweet'],
  });

  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.equal(res.body.flavors.length, 1);
  const flavor = res.body.flavors[0];
  assert.equal(flavor.name, 'Vanilla Bean');
  assert.equal(flavor.description, 'Classic vanilla');
  assert.deepEqual(flavor.tags, ['classic', 'sweet']);
  assert.equal(flavor.averageRating, null);
  assert.equal(flavor.reviewCount, 0);
});

test('FR-005: no flavors exist returns an empty list with no placeholder content', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { flavors: [] });
});

test('FR-005: response returns within 2 seconds under normal load', async () => {
  const app = await createApp();
  for (let i = 0; i < 10; i += 1) {
    const flavor = await insertFlavor(app, {
      name: `Flavor ${i}`,
      description: 'desc',
      tags: ['tag'],
    });
    await insertReview(app, flavor.id, 4);
  }

  const start = Date.now();
  const res = await app.inject('GET', '/api/flavors');
  const elapsed = Date.now() - start;

  assert.equal(res.status, 200);
  assert.ok(elapsed < 2000, `expected under 2000ms, got ${elapsed}ms`);
});

test('FR-007: filtering by a name substring returns only matching flavors', async () => {
  const app = await createApp();
  await insertFlavor(app, { name: 'Vanilla Bean', description: 'd', tags: [] });
  await insertFlavor(app, { name: 'Vanilla Swirl', description: 'd', tags: [] });
  await insertFlavor(app, { name: 'Chocolate Fudge', description: 'd', tags: [] });

  const res = await app.inject('GET', '/api/flavors?name=vanilla');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name).sort();
  assert.deepEqual(names, ['Vanilla Bean', 'Vanilla Swirl']);
});

test('FR-007: filtering by a tag returns only flavors carrying that tag', async () => {
  const app = await createApp();
  await insertFlavor(app, { name: 'A', description: 'd', tags: ['Nutty'] });
  await insertFlavor(app, { name: 'B', description: 'd', tags: ['nutty', 'sweet'] });
  await insertFlavor(app, { name: 'C', description: 'd', tags: ['fruity'] });

  const res = await app.inject('GET', '/api/flavors?tag=NUTTY');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name).sort();
  assert.deepEqual(names, ['A', 'B']);
});

test('FR-007: filtering by minimum average rating is inclusive of the threshold', async () => {
  const app = await createApp();
  const a = await insertFlavor(app, { name: 'A', description: 'd', tags: [] });
  const b = await insertFlavor(app, { name: 'B', description: 'd', tags: [] });
  const c = await insertFlavor(app, { name: 'C', description: 'd', tags: [] });
  await insertReview(app, a.id, 3);
  await insertReview(app, b.id, 4);
  await insertReview(app, c.id, 5);

  const res = await app.inject('GET', '/api/flavors?minRating=4');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name).sort();
  assert.deepEqual(names, ['B', 'C']);
});

test('FR-007: name, tag and minimum-rating filters combine with AND', async () => {
  const app = await createApp();
  const match = await insertFlavor(app, {
    name: 'Vanilla Bean',
    description: 'd',
    tags: ['classic'],
  });
  await insertReview(app, match.id, 5);

  const wrongName = await insertFlavor(app, {
    name: 'Chocolate Bean',
    description: 'd',
    tags: ['classic'],
  });
  await insertReview(app, wrongName.id, 5);

  const wrongTag = await insertFlavor(app, {
    name: 'Vanilla Swirl',
    description: 'd',
    tags: ['fruity'],
  });
  await insertReview(app, wrongTag.id, 5);

  const wrongRating = await insertFlavor(app, {
    name: 'Vanilla Twist',
    description: 'd',
    tags: ['classic'],
  });
  await insertReview(app, wrongRating.id, 2);

  const res = await app.inject(
    'GET',
    '/api/flavors?name=vanilla&tag=classic&minRating=4'
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.flavors.length, 1);
  assert.equal(res.body.flavors[0].name, 'Vanilla Bean');
});

test('FR-007: no flavor matches the supplied filters returns an empty list', async () => {
  const app = await createApp();
  await insertFlavor(app, { name: 'Vanilla Bean', description: 'd', tags: ['classic'] });

  const res = await app.inject('GET', '/api/flavors?name=doesnotexist');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { flavors: [] });
});

test('FR-008: sortBy=rating orders flavors from highest to lowest average rating', async () => {
  const app = await createApp();
  const low = await insertFlavor(app, { name: 'Low', description: 'd', tags: [] });
  const high = await insertFlavor(app, { name: 'High', description: 'd', tags: [] });
  const noReviews = await insertFlavor(app, { name: 'NoReviews', description: 'd', tags: [] });
  await insertReview(app, low.id, 2);
  await insertReview(app, high.id, 5);

  const res = await app.inject('GET', '/api/flavors?sortBy=rating');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name);
  assert.deepEqual(names, ['High', 'Low', 'NoReviews']);
});

test('FR-008: sortBy=popularity orders flavors by visible review count, excluding hidden reviews', async () => {
  const app = await createApp();
  const mostReviewed = await insertFlavor(app, { name: 'Most', description: 'd', tags: [] });
  const fewerReviewed = await insertFlavor(app, { name: 'Fewer', description: 'd', tags: [] });
  const noReviews = await insertFlavor(app, { name: 'NoReviews', description: 'd', tags: [] });

  await insertReview(app, mostReviewed.id, 4, 'visible');
  await insertReview(app, mostReviewed.id, 5, 'visible');
  await insertReview(app, mostReviewed.id, 3, 'visible');

  await insertReview(app, fewerReviewed.id, 4, 'visible');
  await insertReview(app, fewerReviewed.id, 5, 'hidden');
  await insertReview(app, fewerReviewed.id, 1, 'hidden');

  const res = await app.inject('GET', '/api/flavors?sortBy=popularity');
  assert.equal(res.status, 200);
  const result = res.body.flavors;
  assert.deepEqual(
    result.map((f) => f.name),
    ['Most', 'Fewer', 'NoReviews']
  );
  assert.equal(result.find((f) => f.name === 'Fewer').reviewCount, 1);
  assert.equal(result.find((f) => f.name === 'Most').reviewCount, 3);
});

test('FR-008: a flavor with zero reviews ranks lowest under sortBy=rating without error', async () => {
  const app = await createApp();
  const hasReviews = await insertFlavor(app, { name: 'HasReviews', description: 'd', tags: [] });
  const noReviews = await insertFlavor(app, { name: 'NoReviews', description: 'd', tags: [] });
  await insertReview(app, hasReviews.id, 1);

  const res = await app.inject('GET', '/api/flavors?sortBy=rating');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name);
  assert.equal(names[names.length - 1], 'NoReviews');
});

test('FR-008: a flavor with zero reviews ranks lowest under sortBy=popularity without error', async () => {
  const app = await createApp();
  const hasReviews = await insertFlavor(app, { name: 'HasReviews', description: 'd', tags: [] });
  const noReviews = await insertFlavor(app, { name: 'NoReviews', description: 'd', tags: [] });
  await insertReview(app, hasReviews.id, 1);

  const res = await app.inject('GET', '/api/flavors?sortBy=popularity');
  assert.equal(res.status, 200);
  const names = res.body.flavors.map((f) => f.name);
  assert.equal(names[names.length - 1], 'NoReviews');
});

// ---------- UI unit tests ----------

test('FR-005: renderAccountSummary shows signed-in staff state', () => {
  const html = renderAccountSummary({
    signedIn: true,
    email: 'staff@example.com',
    isStaff: true,
  });
  assert.ok(html.includes('Signed in as staff@example.com'));
  assert.ok(html.includes('data-catalog-signout'));
  assert.ok(html.includes('Sign out'));
  assert.ok(html.includes('class="badge'));
  assert.ok(html.includes('Staff'));
});

test('FR-005: renderAccountSummary shows not-signed-in state with sign in/up links', () => {
  const html = renderAccountSummary(undefined);
  assert.ok(html.includes('Not signed in'));
  assert.ok(html.includes('<a href="#/account">'));
  assert.ok(html.includes('Sign in'));
  assert.ok(html.includes('Sign up'));
});

test('FR-007: renderFilters includes the filter form fields and actions', () => {
  const html = renderFilters({});
  assert.ok(html.includes('<form data-filter-form'));
  assert.ok(html.includes('name="name"'));
  assert.ok(html.includes('name="tag"'));
  assert.ok(html.includes('name="minRating"'));
  assert.ok(html.includes('name="sortBy"'));
  assert.ok(html.includes('data-apply'));
  assert.ok(html.includes('Apply'));
  assert.ok(html.includes('data-clear'));
  assert.ok(html.includes('Clear'));
  for (const value of ['1', '2', '3', '4', '5']) {
    assert.ok(html.includes(`value="${value}"`), `missing minRating option ${value}`);
  }
  assert.ok(html.includes('value="rating"'));
  assert.ok(html.includes('Rating'));
  assert.ok(html.includes('value="popularity"'));
  assert.ok(html.includes('Popularity'));
});

test('FR-007/FR-008: renderFilters marks the supplied minRating and sortBy as selected', () => {
  const html = renderFilters({ minRating: '3', sortBy: 'popularity' });

  const minRatingOptionMatch = html.match(/<option[^>]*value="3"[^>]*>[^<]*<\/option>/);
  assert.ok(minRatingOptionMatch, 'expected a value="3" option');
  assert.ok(minRatingOptionMatch[0].includes('selected'));

  const sortByOptionMatch = html.match(/<option[^>]*value="popularity"[^>]*>[^<]*<\/option>/);
  assert.ok(sortByOptionMatch, 'expected a value="popularity" option');
  assert.ok(sortByOptionMatch[0].includes('selected'));
});

test('FR-005: renderFlavorsTable shows the loading state', () => {
  const html = renderFlavorsTable({ loading: true, error: null, flavors: null, hasFilters: false });
  assert.ok(html.includes('Loading flavors…'));
});

test('FR-005: renderFlavorsTable shows an error banner', () => {
  const html = renderFlavorsTable({
    loading: false,
    error: 'network failure',
    flavors: null,
    hasFilters: false,
  });
  assert.ok(html.includes('Could not load flavors — try again'));
});

test('FR-007: renderFlavorsTable shows the filtered-empty state when filters are active', () => {
  const html = renderFlavorsTable({ loading: false, error: null, flavors: [], hasFilters: true });
  assert.ok(html.includes('No flavors match your filters — try Clear to see the full catalog'));
});

test('FR-005: renderFlavorsTable shows the no-flavors-yet empty state when no filters are active', () => {
  const html = renderFlavorsTable({ loading: false, error: null, flavors: [], hasFilters: false });
  assert.ok(html.includes('No flavors yet — staff can add the first one above'));
});

test('FR-005/FR-008: renderFlavorsTable renders flavor rows with tags, rating and review count', () => {
  const flavors = [
    {
      id: 'flavor-1',
      name: 'Vanilla Bean',
      description: 'Classic vanilla',
      tags: ['classic', 'sweet'],
      averageRating: null,
      reviewCount: 0,
    },
    {
      id: 'flavor-2',
      name: 'Choco Fudge',
      description: 'Rich chocolate',
      tags: ['rich'],
      averageRating: 4.5,
      reviewCount: 10,
    },
  ];

  const html = renderFlavorsTable({ loading: false, error: null, flavors, hasFilters: false });

  assert.ok(html.includes('Vanilla Bean'));
  assert.ok(html.includes('Choco Fudge'));
  assert.ok(html.includes('No ratings yet'));
  assert.ok(html.includes('4.5 ★'));
  assert.ok(html.includes('10'));
  assert.ok(html.includes('data-view="flavor-1"'));
  assert.ok(html.includes('data-view="flavor-2"'));
  assert.ok(html.includes('View'));
  assert.ok(html.includes('classic'));
  assert.ok(html.includes('sweet'));
  assert.ok(html.includes('rich'));

  const chipCount = (html.match(/class="chip"/g) || []).length;
  assert.equal(chipCount, 3);
});

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { HttpError } from '../lib/router.js';
import registerCatalog, {
  parseTagsParam,
  validateMinRating,
  queryFlavors,
  toPublicFlavor,
  toDetailFlavor,
} from '../routes/catalog.js';
import {
  buildCatalogQuery,
  renderFlavorCard,
  renderEmptyState,
  renderReviewItem,
} from '../public/features/catalog.js';
import { formatDate } from '../public/lib/ui.js';

function makeFlavor(overrides = {}) {
  return {
    name: 'Vanilla Bean',
    description: 'Classic vanilla',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// routes/catalog.js pure exports
// ---------------------------------------------------------------------------

describe('routes/catalog.js: register', () => {
  test('exports a register function', () => {
    assert.equal(typeof registerCatalog, 'function');
  });
});

describe('routes/catalog.js: parseTagsParam', () => {
  test('returns [] for undefined', () => {
    assert.deepEqual(parseTagsParam(undefined), []);
  });

  test('returns [] for empty string', () => {
    assert.deepEqual(parseTagsParam(''), []);
  });

  test('returns single tag array for one tag', () => {
    assert.deepEqual(parseTagsParam('vegan'), ['vegan']);
  });

  test('splits comma-separated tags', () => {
    assert.deepEqual(parseTagsParam('vegan,dairy-free'), ['vegan', 'dairy-free']);
  });

  test('trims whitespace around tags', () => {
    assert.deepEqual(parseTagsParam(' vegan , dairy-free '), ['vegan', 'dairy-free']);
  });

  test('drops empty parts from double commas', () => {
    assert.deepEqual(parseTagsParam('vegan,,dairy-free'), ['vegan', 'dairy-free']);
  });
});

describe('routes/catalog.js: validateMinRating', () => {
  test('returns null for undefined', () => {
    assert.equal(validateMinRating(undefined), null);
  });

  test('returns null for empty string', () => {
    assert.equal(validateMinRating(''), null);
  });

  test('returns integer for valid value "3"', () => {
    assert.equal(validateMinRating('3'), 3);
  });

  test('returns integer for valid value "1"', () => {
    assert.equal(validateMinRating('1'), 1);
  });

  test('returns integer for valid value "5"', () => {
    assert.equal(validateMinRating('5'), 5);
  });

  test('throws HttpError 400 for "0"', () => {
    assert.throws(() => validateMinRating('0'), (err) => {
      assert.ok(err instanceof HttpError);
      assert.equal(err.status, 400);
      assert.equal(err.message, 'minRating must be an integer between 1 and 5');
      return true;
    });
  });

  test('throws HttpError 400 for "6"', () => {
    assert.throws(() => validateMinRating('6'), (err) => {
      assert.ok(err instanceof HttpError);
      assert.equal(err.status, 400);
      return true;
    });
  });

  test('throws HttpError 400 for non-integer "2.5"', () => {
    assert.throws(() => validateMinRating('2.5'), (err) => {
      assert.ok(err instanceof HttpError);
      assert.equal(err.status, 400);
      return true;
    });
  });

  test('throws HttpError 400 for non-numeric "abc"', () => {
    assert.throws(() => validateMinRating('abc'), (err) => {
      assert.ok(err instanceof HttpError);
      assert.equal(err.status, 400);
      return true;
    });
  });
});

describe('routes/catalog.js: queryFlavors', () => {
  const vanilla = makeFlavor({ name: 'Vanilla Bean', tags: ['vegan'], averageRating: 4, reviewCount: 10 });
  const chocolate = makeFlavor({ name: 'Chocolate', tags: ['dairy-free'], averageRating: 5, reviewCount: 3 });
  const strawberry = makeFlavor({ name: 'Strawberry', tags: ['vegan', 'dairy-free'], averageRating: 3, reviewCount: 20 });
  const mystery = makeFlavor({ name: 'Mystery Swirl', tags: [], averageRating: null, reviewCount: 0 });

  test('filters by q substring case-insensitively', () => {
    const result = queryFlavors([vanilla, chocolate], { q: 'van' });
    assert.deepEqual(result.map((f) => f.name), ['Vanilla Bean']);
  });

  test('q with no match returns empty array, no error', () => {
    const result = queryFlavors([vanilla, chocolate], { q: 'zzz' });
    assert.deepEqual(result, []);
  });

  test('filters by tags using OR logic', () => {
    const result = queryFlavors([vanilla, chocolate, strawberry], { tags: ['vegan'] });
    const names = result.map((f) => f.name).sort();
    assert.deepEqual(names, ['Strawberry', 'Vanilla Bean'].sort());
  });

  test('combines q and tags filters (AND)', () => {
    const result = queryFlavors([vanilla, chocolate, strawberry], { q: 'straw', tags: ['vegan'] });
    assert.deepEqual(result.map((f) => f.name), ['Strawberry']);
  });

  test('minRating excludes flavors below threshold', () => {
    const result = queryFlavors([vanilla, chocolate, strawberry], { minRating: 4 });
    const names = result.map((f) => f.name).sort();
    assert.deepEqual(names, ['Chocolate', 'Vanilla Bean'].sort());
  });

  test('minRating always excludes reviewCount=0 flavors', () => {
    const zeroButHighRating = makeFlavor({ name: 'Ghost', averageRating: 5, reviewCount: 0 });
    const result = queryFlavors([zeroButHighRating], { minRating: 1 });
    assert.deepEqual(result, []);
  });

  test('sort=rating orders by averageRating desc, tie-break name asc', () => {
    const a = makeFlavor({ name: 'B Flavor', averageRating: 4, reviewCount: 5 });
    const b = makeFlavor({ name: 'A Flavor', averageRating: 4, reviewCount: 5 });
    const c = makeFlavor({ name: 'C Flavor', averageRating: 5, reviewCount: 5 });
    const result = queryFlavors([a, b, c], { sort: 'rating' });
    assert.deepEqual(result.map((f) => f.name), ['C Flavor', 'A Flavor', 'B Flavor']);
  });

  test('sort=popularity orders by reviewCount desc, tie-break name asc', () => {
    const a = makeFlavor({ name: 'B Flavor', averageRating: 3, reviewCount: 10 });
    const b = makeFlavor({ name: 'A Flavor', averageRating: 3, reviewCount: 10 });
    const c = makeFlavor({ name: 'C Flavor', averageRating: 3, reviewCount: 20 });
    const result = queryFlavors([a, b, c], { sort: 'popularity' });
    assert.deepEqual(result.map((f) => f.name), ['C Flavor', 'A Flavor', 'B Flavor']);
  });

  test('default/unrecognized sort orders alphabetically by name', () => {
    const result = queryFlavors([strawberry, chocolate, vanilla], {});
    assert.deepEqual(result.map((f) => f.name), ['Chocolate', 'Strawberry', 'Vanilla Bean']);
  });

  test('unrated (reviewCount=0) flavors always appear last regardless of sort', () => {
    const resultName = queryFlavors([mystery, vanilla, chocolate], { sort: 'name' });
    assert.equal(resultName[resultName.length - 1].name, 'Mystery Swirl');

    const resultRating = queryFlavors([mystery, vanilla, chocolate], { sort: 'rating' });
    assert.equal(resultRating[resultRating.length - 1].name, 'Mystery Swirl');

    const resultPopularity = queryFlavors([mystery, vanilla, chocolate], { sort: 'popularity' });
    assert.equal(resultPopularity[resultPopularity.length - 1].name, 'Mystery Swirl');
  });

  test('records are returned unmodified (raw shape)', () => {
    const result = queryFlavors([vanilla], {});
    assert.equal(result[0], vanilla);
  });
});

describe('routes/catalog.js: toPublicFlavor', () => {
  test('forces averageRating to null when reviewCount is 0', () => {
    const flavor = { id: '1', name: 'X', description: 'd', status: 'active', tags: ['a'], averageRating: 5, reviewCount: 0, createdAt: 't1', updatedAt: 't2' };
    const result = toPublicFlavor(flavor);
    assert.equal(result.averageRating, null);
  });

  test('keeps stored averageRating when reviewCount > 0', () => {
    const flavor = { id: '1', name: 'X', description: 'd', status: 'active', tags: ['a'], averageRating: 4.2, reviewCount: 3, createdAt: 't1', updatedAt: 't2' };
    const result = toPublicFlavor(flavor);
    assert.equal(result.averageRating, 4.2);
  });

  test('returns exact public shape with timestamps', () => {
    const flavor = { id: '1', name: 'X', description: 'd', status: 'active', tags: ['a'], averageRating: 4, reviewCount: 3, createdAt: 't1', updatedAt: 't2' };
    const result = toPublicFlavor(flavor);
    assert.deepEqual(result, {
      id: '1',
      name: 'X',
      description: 'd',
      tags: ['a'],
      averageRating: 4,
      reviewCount: 3,
      createdAt: 't1',
      updatedAt: 't2',
    });
  });
});

describe('routes/catalog.js: toDetailFlavor', () => {
  test('forces averageRating to null when reviewCount is 0', () => {
    const flavor = { id: '1', name: 'X', description: 'd', status: 'active', tags: ['a'], averageRating: 5, reviewCount: 0, createdAt: 't1', updatedAt: 't2' };
    const result = toDetailFlavor(flavor);
    assert.equal(result.averageRating, null);
  });

  test('returns exact detail shape without timestamps', () => {
    const flavor = { id: '1', name: 'X', description: 'd', status: 'active', tags: ['a'], averageRating: 4, reviewCount: 3, createdAt: 't1', updatedAt: 't2' };
    const result = toDetailFlavor(flavor);
    assert.deepEqual(result, {
      id: '1',
      name: 'X',
      description: 'd',
      tags: ['a'],
      averageRating: 4,
      reviewCount: 3,
    });
  });
});

// ---------------------------------------------------------------------------
// API endpoints (via createApp / app.inject)
// ---------------------------------------------------------------------------

describe('GET /api/catalog/flavors', () => {
  test('returns empty list when no flavors exist, no error', async () => {
    const app = await createApp();
    const res = await app.inject('GET', '/api/catalog/flavors');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors, []);
  });

  test('returns only active flavors, each with full public shape', async () => {
    const app = await createApp();
    const active = app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean', description: 'Classic', tags: ['vegan'], averageRating: 4, reviewCount: 2 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Archived One', status: 'archived' }));

    const res = await app.inject('GET', '/api/catalog/flavors');
    assert.equal(res.status, 200);
    assert.equal(res.body.flavors.length, 1);
    const flavor = res.body.flavors[0];
    assert.equal(flavor.id, active.id);
    assert.equal(flavor.name, 'Vanilla Bean');
    assert.equal(flavor.description, 'Classic');
    assert.deepEqual(flavor.tags, ['vegan']);
    assert.equal(flavor.averageRating, 4);
    assert.equal(flavor.reviewCount, 2);
    assert.ok('createdAt' in flavor);
    assert.ok('updatedAt' in flavor);
  });

  test('q filters by case-insensitive substring match', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean' }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Chocolate' }));

    const res = await app.inject('GET', '/api/catalog/flavors?q=van');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors.map((f) => f.name), ['Vanilla Bean']);
  });

  test('q with no match returns empty result, no error', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean' }));

    const res = await app.inject('GET', '/api/catalog/flavors?q=zzz');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors, []);
  });

  test('tags filter uses comma-separated single query param with OR semantics', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean', tags: ['vegan'] }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Chocolate', tags: ['dairy-free'] }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Mango', tags: ['gluten-free'] }));

    const res = await app.inject('GET', '/api/catalog/flavors?tags=vegan,dairy-free');
    assert.equal(res.status, 200);
    const names = res.body.flavors.map((f) => f.name).sort();
    assert.deepEqual(names, ['Chocolate', 'Vanilla Bean'].sort());
  });

  test('minRating=4 keeps only flavors with averageRating >= 4 and reviewCount > 0', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'High', averageRating: 4, reviewCount: 5 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Low', averageRating: 2, reviewCount: 5 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Unrated', averageRating: null, reviewCount: 0 }));

    const res = await app.inject('GET', '/api/catalog/flavors?minRating=4');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors.map((f) => f.name), ['High']);
  });

  test('minRating outside 1-5 returns 400 with error', async () => {
    const app = await createApp();
    const res = await app.inject('GET', '/api/catalog/flavors?minRating=9');
    assert.equal(res.status, 400);
    assert.equal(res.body.error, 'minRating must be an integer between 1 and 5');
  });

  test('sort=rating orders by averageRating descending, unrated last', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Low', averageRating: 2, reviewCount: 5 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'High', averageRating: 5, reviewCount: 5 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Unrated', averageRating: null, reviewCount: 0 }));

    const res = await app.inject('GET', '/api/catalog/flavors?sort=rating');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors.map((f) => f.name), ['High', 'Low', 'Unrated']);
  });

  test('sort=popularity orders by reviewCount descending, unrated last', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Few', averageRating: 4, reviewCount: 2 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Many', averageRating: 3, reviewCount: 20 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Unrated', averageRating: null, reviewCount: 0 }));

    const res = await app.inject('GET', '/api/catalog/flavors?sort=popularity');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors.map((f) => f.name), ['Many', 'Few', 'Unrated']);
  });

  test('default sort is alphabetical by name', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Zebra Cake', averageRating: 3, reviewCount: 1 }));
    app.store.collection('flavors').insert(makeFlavor({ name: 'Apple Pie', averageRating: 3, reviewCount: 1 }));

    const res = await app.inject('GET', '/api/catalog/flavors');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.flavors.map((f) => f.name), ['Apple Pie', 'Zebra Cake']);
  });

  test('responds within 2 seconds under normal load', async () => {
    const app = await createApp();
    app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean' }));
    const start = Date.now();
    const res = await app.inject('GET', '/api/catalog/flavors');
    const elapsed = Date.now() - start;
    assert.equal(res.status, 200);
    assert.ok(elapsed < 2000, `expected response within 2000ms, took ${elapsed}ms`);
  });
});

describe('GET /api/catalog/flavors/:id', () => {
  test('returns flavor detail and visible reviews for an existing active flavor', async () => {
    const app = await createApp();
    const flavor = app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean', description: 'desc', tags: ['vegan'], averageRating: 4.5, reviewCount: 1 }));
    const member = app.store.collection('members').insert({ displayName: 'Jane Doe' });
    const review = app.store.collection('reviews').insert({ flavorId: flavor.id, memberId: member.id, rating: 5, text: 'Great!', status: 'visible' });

    const res = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
    assert.equal(res.status, 200);
    assert.equal(res.body.flavor.id, flavor.id);
    assert.equal(res.body.flavor.name, 'Vanilla Bean');
    assert.equal(res.body.flavor.description, 'desc');
    assert.deepEqual(res.body.flavor.tags, ['vegan']);
    assert.equal(res.body.flavor.averageRating, 4.5);
    assert.equal(res.body.flavor.reviewCount, 1);
    assert.equal(res.body.reviews.length, 1);
    assert.equal(res.body.reviews[0].id, review.id);
    assert.equal(res.body.reviews[0].displayName, 'Jane Doe');
    assert.equal(res.body.reviews[0].rating, 5);
    assert.equal(res.body.reviews[0].text, 'Great!');
    assert.ok('createdAt' in res.body.reviews[0]);
  });

  test('excludes hidden and removed reviews from the list', async () => {
    const app = await createApp();
    const flavor = app.store.collection('flavors').insert(makeFlavor({ name: 'Vanilla Bean', reviewCount: 1, averageRating: 5 }));
    const member = app.store.collection('members').insert({ displayName: 'Jane Doe' });
    const visible = app.store.collection('reviews').insert({ flavorId: flavor.id, memberId: member.id, rating: 5, text: 'Good', status: 'visible' });
    app.store.collection('reviews').insert({ flavorId: flavor.id, memberId: member.id, rating: 1, text: 'Hidden one', status: 'hidden' });
    app.store.collection('reviews').insert({ flavorId: flavor.id, memberId: member.id, rating: 2, text: 'Removed one', status: 'removed' });

    const res = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
    assert.equal(res.status, 200);
    assert.equal(res.body.reviews.length, 1);
    assert.equal(res.body.reviews[0].id, visible.id);
  });

  test('averageRating is null when reviewCount is 0 even for existing flavor', async () => {
    const app = await createApp();
    const flavor = app.store.collection('flavors').insert(makeFlavor({ name: 'No Reviews Yet', averageRating: null, reviewCount: 0 }));

    const res = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
    assert.equal(res.status, 200);
    assert.equal(res.body.flavor.averageRating, null);
    assert.deepEqual(res.body.reviews, []);
  });

  test('returns 404 for a missing flavor id', async () => {
    const app = await createApp();
    const res = await app.inject('GET', '/api/catalog/flavors/does-not-exist');
    assert.equal(res.status, 404);
    assert.ok(res.body.error);
  });

  test('returns 404 for an archived flavor', async () => {
    const app = await createApp();
    const flavor = app.store.collection('flavors').insert(makeFlavor({ name: 'Retired Flavor', status: 'archived' }));
    const res = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
    assert.equal(res.status, 404);
    assert.ok(res.body.error);
  });
});

describe('GET /api/catalog/tags', () => {
  test('returns the full tag vocabulary sorted by name', async () => {
    const app = await createApp();
    app.store.collection('tags').insert({ name: 'vegan' });
    app.store.collection('tags').insert({ name: 'dairy-free' });

    const res = await app.inject('GET', '/api/catalog/tags');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.tags.map((t) => t.name), ['dairy-free', 'vegan']);
    for (const tag of res.body.tags) {
      assert.ok('id' in tag);
      assert.ok('name' in tag);
    }
  });

  test('returns an empty list when no tags exist', async () => {
    const app = await createApp();
    const res = await app.inject('GET', '/api/catalog/tags');
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.tags, []);
  });
});

// ---------------------------------------------------------------------------
// public/features/catalog.js pure exports
// ---------------------------------------------------------------------------

describe('public/features/catalog.js: buildCatalogQuery', () => {
  test('returns empty string when nothing to encode', () => {
    assert.equal(buildCatalogQuery(), '');
    assert.equal(buildCatalogQuery({ q: '', tags: [], minRating: null, sort: 'name' }), '');
  });

  test('encodes q when non-empty', () => {
    const query = buildCatalogQuery({ q: 'vanilla' });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.get('q'), 'vanilla');
  });

  test('encodes tags joined by comma when present', () => {
    const query = buildCatalogQuery({ tags: ['vegan', 'dairy-free'] });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.get('tags'), 'vegan,dairy-free');
  });

  test('omits tags param when tags array is empty', () => {
    const query = buildCatalogQuery({ tags: [] });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.has('tags'), false);
  });

  test('encodes minRating when not null', () => {
    const query = buildCatalogQuery({ minRating: 3 });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.get('minRating'), '3');
  });

  test('omits minRating when null', () => {
    const query = buildCatalogQuery({ minRating: null });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.has('minRating'), false);
  });

  test('encodes sort when truthy and not "name"', () => {
    const query = buildCatalogQuery({ sort: 'rating' });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.get('sort'), 'rating');
  });

  test('omits sort when equal to "name" (default)', () => {
    const query = buildCatalogQuery({ sort: 'name' });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.has('sort'), false);
  });

  test('starts with "?" when something is encoded', () => {
    const query = buildCatalogQuery({ q: 'vanilla' });
    assert.ok(query.startsWith('?'));
  });

  test('combines multiple filters together', () => {
    const query = buildCatalogQuery({ q: 'van', tags: ['vegan'], minRating: 4, sort: 'popularity' });
    const params = new URLSearchParams(query.slice(1));
    assert.equal(params.get('q'), 'van');
    assert.equal(params.get('tags'), 'vegan');
    assert.equal(params.get('minRating'), '4');
    assert.equal(params.get('sort'), 'popularity');
  });
});

describe('public/features/catalog.js: renderFlavorCard', () => {
  test('includes name, description and tag badges', () => {
    const html = renderFlavorCard({ id: 'f1', name: 'Vanilla Bean', description: 'Classic flavor', tags: ['vegan', 'dairy-free'], averageRating: 4.2, reviewCount: 10 });
    assert.ok(html.includes('Vanilla Bean'));
    assert.ok(html.includes('Classic flavor'));
    const badgeMatches = [...html.matchAll(/class="[^"]*badge[^"]*"[^>]*>([^<]*)</g)].map((m) => m[1]);
    assert.ok(badgeMatches.some((text) => text.includes('vegan')));
    assert.ok(badgeMatches.some((text) => text.includes('dairy-free')));
  });

  test('shows "No ratings yet" when averageRating is null', () => {
    const html = renderFlavorCard({ id: 'f1', name: 'Mystery', description: 'desc', tags: [], averageRating: null, reviewCount: 0 });
    assert.ok(html.includes('No ratings yet'));
  });

  test('shows averageRating and reviewCount when not null', () => {
    const html = renderFlavorCard({ id: 'f1', name: 'Vanilla Bean', description: 'desc', tags: [], averageRating: 4.2, reviewCount: 10 });
    assert.ok(html.includes('4.2'));
    assert.ok(html.includes('10'));
    assert.ok(!html.includes('No ratings yet'));
  });

  test('includes an Open button with correct data attributes', () => {
    const html = renderFlavorCard({ id: 'abc123', name: 'Vanilla Bean', description: 'desc', tags: [], averageRating: null, reviewCount: 0 });
    assert.ok(html.includes('btn primary'));
    assert.ok(html.includes('data-action="open-flavor"'));
    assert.ok(html.includes('data-id="abc123"'));
    assert.ok(html.includes('Open'));
  });
});

describe('public/features/catalog.js: renderEmptyState', () => {
  test('includes card and empty classes with the message', () => {
    const html = renderEmptyState('No flavors found');
    assert.ok(html.includes('card'));
    assert.ok(html.includes('empty'));
    assert.ok(html.includes('No flavors found'));
  });
});

describe('public/features/catalog.js: renderReviewItem', () => {
  test('includes displayName, rating, text, formatted date and data-id', () => {
    const review = { id: 'r1', displayName: 'Jane Doe', rating: 5, text: 'Loved it!', createdAt: '2026-01-15T10:00:00.000Z' };
    const html = renderReviewItem(review);
    assert.ok(html.includes('Jane Doe'));
    assert.ok(html.includes('5'));
    assert.ok(html.includes('Loved it!'));
    assert.ok(html.includes(formatDate(review.createdAt)));
    assert.ok(html.includes('data-id="r1"'));
  });
});

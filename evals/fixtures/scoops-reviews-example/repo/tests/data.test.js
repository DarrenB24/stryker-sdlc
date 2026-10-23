// Flavor/Review data entity tests (TR-018..TR-022): mandatory fields, tag normalization,
// rating/text validation, and average_rating/popularity recalculation from visible reviews.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';

async function login(app, email) {
  const res = await app.inject('POST', '/api/auth/login', { email });
  return res.body.sessionId;
}

async function staffSession(app) {
  return login(app, 'admin@example.com');
}

test('TR-018: creating a flavor persists name/description and normalizes tags for filtering', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const create = await app.inject('POST', '/api/flavors', { name: 'Vanilla Bean', description: 'Classic', tags: [' Vegan ', 'Nut-Free'] }, staff);
  assert.equal(create.status, 201);
  assert.equal(create.body.name, 'Vanilla Bean');
  assert.equal(create.body.description, 'Classic');
  assert.deepEqual(create.body.tags, ['vegan', 'nut-free']);

  const byTag = await app.inject('GET', '/api/flavors?tags=vegan');
  assert.equal(byTag.status, 200);
  assert.equal(byTag.body.length, 1);
  assert.equal(byTag.body[0].id, create.body.id);
});

test('TR-018: updating a flavor persists name/description and re-normalizes tags', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const create = await app.inject('POST', '/api/flavors', { name: 'Mint', tags: [] }, staff);
  const update = await app.inject('PUT', `/api/flavors/${create.body.id}`, { description: 'Refreshing', tags: [' Gluten Free '] }, staff);
  assert.equal(update.status, 200);
  assert.equal(update.body.description, 'Refreshing');
  assert.deepEqual(update.body.tags, ['gluten free']);

  const byTag = await app.inject('GET', '/api/flavors?tags=gluten%20free');
  assert.equal(byTag.body.length, 1);
});

test('TR-019: review records hold fields linking to a flavor, author, rating/text, and visibility state', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Strawberry' }, staff);
  const sessionId = await login(app, 'member@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4, text: 'Great!' }, sessionId);
  assert.equal(review.status, 201);
  assert.equal(review.body.flavor_id, flavor.body.id);
  assert.equal(review.body.author_id, 'member@example.com');
  assert.equal(review.body.rating, 4);
  assert.equal(review.body.text, 'Great!');
  assert.equal(review.body.hidden, false);
});

test('TR-020: create rejects rating 0 or 6 with a VALIDATION_ERROR naming the field', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Chocolate' }, staff);
  const sessionId = await login(app, 'member@example.com');

  const zero = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 0 }, sessionId);
  assert.equal(zero.status, 400);
  assert.equal(zero.body.error.code, 'VALIDATION_ERROR');
  assert.deepEqual(zero.body.error.fields, ['rating']);

  const six = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 6 }, sessionId);
  assert.equal(six.status, 400);
  assert.deepEqual(six.body.error.fields, ['rating']);
});

test('TR-020: create rejects text longer than 2000 characters with a VALIDATION_ERROR naming the field', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Pistachio' }, staff);
  const sessionId = await login(app, 'member@example.com');

  const tooLong = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3, text: 'a'.repeat(2001) }, sessionId);
  assert.equal(tooLong.status, 400);
  assert.equal(tooLong.body.error.code, 'VALIDATION_ERROR');
  assert.deepEqual(tooLong.body.error.fields, ['text']);
});

test('TR-020: edit rejects an out-of-range rating and an over-length text, naming both fields', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Coffee' }, staff);
  const sessionId = await login(app, 'member@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3, text: 'ok' }, sessionId);

  const edit = await app.inject('PUT', `/api/reviews/${review.body.id}`, { rating: 6, text: 'b'.repeat(2001) }, sessionId);
  assert.equal(edit.status, 400);
  assert.equal(edit.body.error.code, 'VALIDATION_ERROR');
  assert.deepEqual(edit.body.error.fields, ['rating', 'text']);
});

test('TR-021: average_rating is the mean of visible reviews and updates immediately on create', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Rocky Road' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');

  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, alice);
  const afterFirst = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(afterFirst.body.average_rating, 4);

  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, bob);
  const afterSecond = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(afterSecond.body.average_rating, 4.5);
});

test('TR-021: hidden and deleted reviews are excluded from the average rating', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Cookie Dough' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');

  const r1 = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 2 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, bob);

  const hide = await app.inject('PATCH', `/api/reviews/${r1.body.id}`, { hidden: true }, staff);
  assert.equal(hide.status, 200);
  let flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.average_rating, 5);

  const unhide = await app.inject('PATCH', `/api/reviews/${r1.body.id}`, { hidden: false }, staff);
  assert.equal(unhide.status, 200);
  flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.average_rating, 3.5);

  const remove = await app.inject('DELETE', `/api/reviews/${r1.body.id}`, {}, staff);
  assert.equal(remove.status, 204);
  flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.average_rating, 5);
});

test('TR-022: popularity is the count of visible reviews and updates on hide/unhide/delete/remove', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Birthday Cake' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');

  const r1 = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, alice);
  const r2 = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, bob);
  let flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.popularity, 2);

  await app.inject('PATCH', `/api/reviews/${r1.body.id}`, { hidden: true }, staff);
  flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.popularity, 1);

  await app.inject('PATCH', `/api/reviews/${r1.body.id}`, { hidden: false }, staff);
  flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.popularity, 2);

  await app.inject('DELETE', `/api/reviews/${r2.body.id}`, {}, staff);
  flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.popularity, 1);
});

test('duplicate review from the same author on the same flavor is rejected with 409', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Mango' }, staff);
  const sessionId = await login(app, 'member@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, sessionId);
  const dup = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, sessionId);
  assert.equal(dup.status, 409);
  assert.equal(dup.body.error.code, 'DUPLICATE_REVIEW');
});

test('TR-008: review visibility states are persisted distinctly as visible, hidden, and deleted', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Neapolitan' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');
  const carol = await login(app, 'carol@example.com');

  const visible = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, alice);
  assert.equal(visible.body.hidden, false);
  assert.equal(visible.body.deleted, false);

  const toHide = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, bob);
  const hidden = await app.inject('PATCH', `/api/reviews/${toHide.body.id}`, { hidden: true }, staff);
  assert.equal(hidden.status, 200);
  assert.equal(hidden.body.hidden, true);
  assert.equal(hidden.body.deleted, false);

  const toDelete = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 2 }, carol);
  const del = await app.inject('DELETE', `/api/reviews/${toDelete.body.id}`, {}, carol);
  assert.equal(del.status, 204);

  const listForVisitor = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`);
  assert.deepEqual(listForVisitor.body.map(r => r.id), [visible.body.id]);

  const listForStaff = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`, {}, staff);
  assert.deepEqual(listForStaff.body.map(r => r.id).sort(), [visible.body.id, toHide.body.id].sort());
});

test('TR-012: a member can delete their own review, which disappears for visitors/members and recalculates the average', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Peach Sorbet' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');

  const r1 = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 1 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, bob);

  const del = await app.inject('DELETE', `/api/reviews/${r1.body.id}`, {}, alice);
  assert.equal(del.status, 204);

  const asVisitor = await app.inject('GET', `/api/reviews/${r1.body.id}`);
  assert.equal(asVisitor.status, 404);

  const asMember = await app.inject('GET', `/api/reviews/${r1.body.id}`, {}, bob);
  assert.equal(asMember.status, 404);

  const flavorNow = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(flavorNow.body.average_rating, 5);
  assert.equal(flavorNow.body.popularity, 1);
});

test('a member cannot delete another member\'s review (403), and deleting an already-deleted review 404s', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Blueberry' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');

  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, alice);

  const forbidden = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, bob);
  assert.equal(forbidden.status, 403);
  assert.equal(forbidden.body.error.code, 'FORBIDDEN');

  const del = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, alice);
  assert.equal(del.status, 204);

  const again = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, alice);
  assert.equal(again.status, 404);
});

test('TR-014: staff can permanently remove a review so it is absent from staff moderation listings too', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Hazelnut' }, staff);
  const alice = await login(app, 'alice@example.com');

  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, alice);
  const remove = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(remove.status, 204);

  const asStaff = await app.inject('GET', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(asStaff.status, 404);

  const staffListing = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`, {}, staff);
  assert.equal(staffListing.body.length, 0);
});

test('TR-010: duplicate review conflict returns a standardized 409 payload with a field indicator', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Fig' }, staff);
  const sessionId = await login(app, 'member@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, sessionId);

  const dup = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, sessionId);
  assert.equal(dup.status, 409);
  assert.equal(dup.body.error.code, 'DUPLICATE_REVIEW');
  assert.equal(typeof dup.body.error.message, 'string');
  assert.ok(dup.body.error.message.length > 0);
  assert.deepEqual(dup.body.error.fields, ['flavor_id']);
});

test('TR-010: a member may submit a new review for the same flavor after deleting their prior one', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Guava' }, staff);
  const sessionId = await login(app, 'member@example.com');

  const first = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 2 }, sessionId);
  await app.inject('DELETE', `/api/reviews/${first.body.id}`, {}, sessionId);

  const second = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, sessionId);
  assert.equal(second.status, 201);
  assert.equal(second.body.deleted, false);
});

test('TR-015: removed flavors block new review creation while retaining existing reviews', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Toffee' }, staff);
  const alice = await login(app, 'alice@example.com');

  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, alice);

  const removeFlavor = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`, {}, staff);
  assert.equal(removeFlavor.status, 204);

  const bob = await login(app, 'bob@example.com');
  const blocked = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, bob);
  assert.equal(blocked.status, 404);
  assert.equal(blocked.body.error.code, 'NOT_FOUND');

  const stillThere = await app.inject('GET', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(stillThere.status, 200);
});

test('TR-016: catalog browse/search/filter/sort exclude soft-deleted flavors', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const kept = await app.inject('POST', '/api/flavors', { name: 'Apple Pie', tags: ['pie'] }, staff);
  const removed = await app.inject('POST', '/api/flavors', { name: 'Banana Split', tags: ['pie'] }, staff);

  await app.inject('DELETE', `/api/flavors/${removed.body.id}`, {}, staff);

  const browse = await app.inject('GET', '/api/flavors');
  assert.deepEqual(browse.body.map(f => f.id), [kept.body.id]);

  const filtered = await app.inject('GET', '/api/flavors?tags=pie');
  assert.deepEqual(filtered.body.map(f => f.id), [kept.body.id]);

  const sorted = await app.inject('GET', '/api/flavors?sort=popularity');
  assert.deepEqual(sorted.body.map(f => f.id), [kept.body.id]);
});

test('TR-017: sort=popularity orders by visible review count desc, then average rating desc, then name A-Z', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const a = await app.inject('POST', '/api/flavors', { name: 'Zesty Lemon' }, staff);
  const b = await app.inject('POST', '/api/flavors', { name: 'Banana' }, staff);
  const c = await app.inject('POST', '/api/flavors', { name: 'Apple' }, staff);
  const d = await app.inject('POST', '/api/flavors', { name: 'No Reviews' }, staff);

  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');
  const carol = await login(app, 'carol@example.com');

  // a: 2 visible reviews, avg 5
  await app.inject('POST', '/api/reviews', { flavor_id: a.body.id, rating: 5 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: a.body.id, rating: 5 }, bob);
  // b: 2 visible reviews, avg 3 (tie on count with a, lower rating)
  await app.inject('POST', '/api/reviews', { flavor_id: b.body.id, rating: 3 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: b.body.id, rating: 3 }, bob);
  // c: 1 visible review
  await app.inject('POST', '/api/reviews', { flavor_id: c.body.id, rating: 4 }, carol);
  // d: 0 reviews

  const sorted = await app.inject('GET', '/api/flavors?sort=popularity');
  assert.equal(sorted.status, 200);
  assert.deepEqual(sorted.body.map(f => f.id), [a.body.id, b.body.id, c.body.id, d.body.id]);

  const lastFlavor = sorted.body.find(f => f.id === d.body.id);
  assert.equal(lastFlavor.popularity, 0);
  assert.equal(lastFlavor.average_rating, 0);
});

test('TR-017: popularity sort breaks ties by name A-Z when count and average rating match', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const z = await app.inject('POST', '/api/flavors', { name: 'Zucchini' }, staff);
  const a = await app.inject('POST', '/api/flavors', { name: 'Almond' }, staff);
  const alice = await login(app, 'alice@example.com');

  await app.inject('POST', '/api/reviews', { flavor_id: z.body.id, rating: 4 }, alice);
  const bob = await login(app, 'bob@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: a.body.id, rating: 4 }, bob);

  const sorted = await app.inject('GET', '/api/flavors?sort=popularity');
  assert.deepEqual(sorted.body.map(f => f.name), ['Almond', 'Zucchini']);
});

test('hidden flavors are 404 for visitors but visible to staff, and average/popularity default to 0', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const create = await app.inject('POST', '/api/flavors', { name: 'Lemon Sorbet' }, staff);
  assert.equal(create.body.average_rating, 0);
  assert.equal(create.body.popularity, 0);

  const hide = await app.inject('DELETE', `/api/flavors/${create.body.id}`, {}, staff);
  assert.equal(hide.status, 204);

  const asVisitor = await app.inject('GET', `/api/flavors/${create.body.id}`);
  assert.equal(asVisitor.status, 404);

  const asStaff = await app.inject('GET', `/api/flavors/${create.body.id}`, {}, staff);
  assert.equal(asStaff.status, 200);
  assert.equal(asStaff.body.hidden, true);
});

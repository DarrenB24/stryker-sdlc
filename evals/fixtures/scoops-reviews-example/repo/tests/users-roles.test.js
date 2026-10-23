// Users & Roles requirements (TR-001..TR-007): visitor/member/staff role model, staff bootstrap
// from the allowlist, ownership-based access control, staff-only flavor/review management, and
// hidden review visibility (DEC-009, DEC-012).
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

// TR-001: visitors (no session) get read-only access to the public catalog and public reviews,
// and are refused on any create/edit/delete or flavor-management action.
test('TR-001: a visitor can browse, filter/sort, and open a flavor without a session', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Vanilla', tags: ['classic'] }, staff);

  const catalog = await app.inject('GET', '/api/flavors');
  assert.equal(catalog.status, 200);

  const filtered = await app.inject('GET', '/api/flavors?tags=classic&sort=rating');
  assert.equal(filtered.status, 200);

  const details = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(details.status, 200);
  assert.equal(details.body.name, 'Vanilla');
});

test('TR-001: a visitor is refused when attempting review create/edit/delete or flavor management', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Strawberry' }, staff);
  const author = await login(app, 'author@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, author);

  const createReview = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 });
  assert.equal(createReview.status, 401);
  assert.equal(createReview.body.error.code, 'UNAUTHORIZED');

  const editReview = await app.inject('PUT', `/api/reviews/${review.body.id}`, { rating: 1 });
  assert.equal(editReview.status, 401);

  const deleteReview = await app.inject('DELETE', `/api/reviews/${review.body.id}`);
  assert.equal(deleteReview.status, 401);

  const createFlavor = await app.inject('POST', '/api/flavors', { name: 'Rogue Flavor' });
  assert.equal(createFlavor.status, 401);

  const updateFlavor = await app.inject('PUT', `/api/flavors/${flavor.body.id}`, { name: 'Renamed' });
  assert.equal(updateFlavor.status, 401);

  const removeFlavor = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`);
  assert.equal(removeFlavor.status, 401);
});

// TR-002 / TR-003: registering/signing in as a non-allowlisted email yields Member permissions
// (own-review create, no moderation/flavor-management); an allowlisted email yields Staff.
test('TR-002: a non-allowlisted email becomes a Member who can create their own review but cannot moderate or manage flavors', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Mint Chip' }, staff);
  const member = await login(app, 'member@example.com');

  const me = await app.inject('GET', '/api/me', {}, member);
  assert.equal(me.body.role, 'member');

  const ownReview = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, member);
  assert.equal(ownReview.status, 201);

  const moderate = await app.inject('PATCH', `/api/reviews/${ownReview.body.id}`, { hidden: true }, member);
  assert.equal(moderate.status, 403);
  assert.equal(moderate.body.error.code, 'FORBIDDEN');

  const manageFlavor = await app.inject('POST', '/api/flavors', { name: 'Member Flavor' }, member);
  assert.equal(manageFlavor.status, 403);
  assert.equal(manageFlavor.body.error.code, 'FORBIDDEN');
});

test('TR-002/TR-003: an allowlisted email becomes Staff with full permissions', async () => {
  const app = await createApp();
  const staff = await staffSession(app);

  const me = await app.inject('GET', '/api/me', {}, staff);
  assert.equal(me.body.role, 'staff');
  assert.equal(me.body.email, 'admin@example.com');

  const flavor = await app.inject('POST', '/api/flavors', { name: 'Staff Flavor' }, staff);
  assert.equal(flavor.status, 201);
});

// TR-003: only the allowlisted email resolves to staff; any other email resolves to member.
test('TR-003: an account matching the staff allowlist is Staff; any other account is not', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const other = await login(app, 'someone-else@example.com');

  const staffMe = await app.inject('GET', '/api/me', {}, staff);
  assert.equal(staffMe.body.role, 'staff');

  const otherMe = await app.inject('GET', '/api/me', {}, other);
  assert.equal(otherMe.body.role, 'member');
});

// TR-004: a member cannot edit/delete another member's review; staff can edit/delete any review.
test('TR-004: Member A cannot edit or delete Member B\'s review, but Staff can', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Cherry' }, staff);
  const memberB = await login(app, 'memberB@example.com');
  const memberA = await login(app, 'memberA@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, memberB);

  const editAttempt = await app.inject('PUT', `/api/reviews/${review.body.id}`, { rating: 1 }, memberA);
  assert.equal(editAttempt.status, 403);
  assert.equal(editAttempt.body.error.code, 'FORBIDDEN');

  const deleteAttempt = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, memberA);
  assert.equal(deleteAttempt.status, 403);
  assert.equal(deleteAttempt.body.error.code, 'FORBIDDEN');

  const staffEdit = await app.inject('PUT', `/api/reviews/${review.body.id}`, { rating: 2 }, staff);
  assert.equal(staffEdit.status, 200);
  assert.equal(staffEdit.body.rating, 2);

  const staffDelete = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(staffDelete.status, 204);
});

// TR-005: only Staff can create, update, remove, or restore flavors.
test('TR-005: a Member cannot create, update, remove, or restore flavors, but Staff can', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Peanut Butter' }, staff);
  const member = await login(app, 'member@example.com');

  const memberCreate = await app.inject('POST', '/api/flavors', { name: 'Member Made' }, member);
  assert.equal(memberCreate.status, 403);
  assert.equal(memberCreate.body.error.code, 'FORBIDDEN');

  const memberUpdate = await app.inject('PUT', `/api/flavors/${flavor.body.id}`, { description: 'hacked' }, member);
  assert.equal(memberUpdate.status, 403);
  assert.equal(memberUpdate.body.error.code, 'FORBIDDEN');

  const memberRemove = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`, {}, member);
  assert.equal(memberRemove.status, 403);
  assert.equal(memberRemove.body.error.code, 'FORBIDDEN');

  const memberRestore = await app.inject('PATCH', `/api/flavors/${flavor.body.id}`, { hidden: false }, member);
  assert.equal(memberRestore.status, 403);
  assert.equal(memberRestore.body.error.code, 'FORBIDDEN');

  const staffUpdate = await app.inject('PUT', `/api/flavors/${flavor.body.id}`, { description: 'Creamy' }, staff);
  assert.equal(staffUpdate.status, 200);
  assert.equal(staffUpdate.body.description, 'Creamy');

  const staffRemove = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`, {}, staff);
  assert.equal(staffRemove.status, 204);

  const staffRestore = await app.inject('PATCH', `/api/flavors/${flavor.body.id}`, { hidden: false }, staff);
  assert.equal(staffRestore.status, 200);
  assert.equal(staffRestore.body.hidden, false);
});

// TR-006: only Staff can hide/unhide/remove a review for moderation.
test('TR-006: a Member cannot hide, unhide, or remove a review for moderation, but Staff can', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Butter Pecan' }, staff);
  const author = await login(app, 'author@example.com');
  const member = await login(app, 'onlooker@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, author);

  const memberHide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, member);
  assert.equal(memberHide.status, 403);
  assert.equal(memberHide.body.error.code, 'FORBIDDEN');

  const memberRemove = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, member);
  assert.equal(memberRemove.status, 403);
  assert.equal(memberRemove.body.error.code, 'FORBIDDEN');

  const staffHide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, staff);
  assert.equal(staffHide.status, 200);
  assert.equal(staffHide.body.hidden, true);

  const staffUnhide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: false }, staff);
  assert.equal(staffUnhide.status, 200);
  assert.equal(staffUnhide.body.hidden, false);

  const staffRemove = await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(staffRemove.status, 204);
});

// TR-007: hidden reviews are shown only to Staff, never to Visitors or Members.
test('TR-007: after Staff hides a review, it is absent from catalog pages for Visitors/Members but present for Staff with a hidden indicator', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Rum Raisin' }, staff);
  const author = await login(app, 'author@example.com');
  const member = await login(app, 'bystander@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3, text: 'meh' }, author);

  const hide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, staff);
  assert.equal(hide.status, 200);
  assert.equal(hide.body.hidden, true);

  const visitorFlavor = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.deepEqual(visitorFlavor.body.reviews.map(r => r.id), []);

  const memberFlavor = await app.inject('GET', `/api/flavors/${flavor.body.id}`, {}, member);
  assert.deepEqual(memberFlavor.body.reviews.map(r => r.id), []);

  const visitorList = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`);
  assert.deepEqual(visitorList.body.map(r => r.id), []);

  const memberList = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`, {}, member);
  assert.deepEqual(memberList.body.map(r => r.id), []);

  const visitorReview = await app.inject('GET', `/api/reviews/${review.body.id}`);
  assert.equal(visitorReview.status, 404);

  const staffFlavor = await app.inject('GET', `/api/flavors/${flavor.body.id}`, {}, staff);
  assert.equal(staffFlavor.body.reviews.length, 1);
  assert.equal(staffFlavor.body.reviews[0].id, review.body.id);
  assert.equal(staffFlavor.body.reviews[0].hidden, true);

  const staffList = await app.inject('GET', `/api/reviews?flavor_id=${flavor.body.id}`, {}, staff);
  assert.equal(staffList.body.length, 1);
  assert.equal(staffList.body[0].hidden, true);

  const staffReview = await app.inject('GET', `/api/reviews/${review.body.id}`, {}, staff);
  assert.equal(staffReview.status, 200);
  assert.equal(staffReview.body.hidden, true);
});

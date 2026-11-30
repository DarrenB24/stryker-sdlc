import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import {
  STATUS_OPTIONS,
  buildQuery,
  statusLabel,
  statusBadgeClass,
  formatExpiry,
  renderEmptyState,
  renderLoading,
  renderRows,
} from '../public/features/tray-search.js';

async function signedInCookie(app) {
  const user = app.store.collection('users').insert({ email: 'tech@example.com', passwordHash: 'x' });
  const { token } = await startSession(app.store, user.id);
  return `sid=${token}`;
}

function iso(offsetMs) {
  return new Date(Date.now() + offsetMs).toISOString();
}

async function seedTrays(app) {
  const trays = app.store.collection('trays');
  const trayA = trays.insert({
    code: 'TR-00001',
    name: 'Hip Kit',
    serviceLine: 'Ortho',
    method: 'Steam',
    wrapping: 'Wrap',
    status: 'assembled',
    sterileExpiryDate: null,
  });
  const trayB = trays.insert({
    code: 'TR-00002',
    name: 'Knee Kit',
    serviceLine: 'Ortho',
    method: 'Steam',
    wrapping: 'Wrap',
    status: 'sterile',
    sterileExpiryDate: iso(7 * 24 * 60 * 60 * 1000),
  });
  const trayC = trays.insert({
    code: 'TR-00003',
    name: 'Spine Set',
    serviceLine: 'Neuro',
    method: 'ETO',
    wrapping: 'Container',
    status: 'sterile',
    sterileExpiryDate: iso(-24 * 60 * 60 * 1000),
  });
  const trayD = trays.insert({
    code: 'TR-00004',
    name: 'Cardiac Pack',
    serviceLine: 'Cardio',
    method: 'Steam',
    wrapping: 'Wrap',
    status: 'quarantined',
    sterileExpiryDate: null,
  });
  return { trayA, trayB, trayC, trayD };
}

// ---- API tests ----

test('FR-010: refuses a search request with no signed-in session', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/trays', null, {});
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Not signed in');
});

test('FR-010: searches by tray code and returns only the matching tray', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayB } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?text=TR-00002', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 1);
  assert.equal(res.body.trays[0].id, trayB.id);
});

test('FR-010: searches by name case-insensitively and returns only the matching tray', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayA } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?text=hip', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 1);
  assert.equal(res.body.trays[0].id, trayA.id);
});

test('FR-010: filters by status and returns only trays matching that status', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayB } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?status=sterile', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 1);
  assert.equal(res.body.trays[0].id, trayB.id);
});

test('FR-010: filters by serviceLine (exact, case-sensitive) and returns only matching trays', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayA, trayB } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?serviceLine=Ortho', null, { cookie });
  assert.equal(res.status, 200);
  const ids = res.body.trays.map((t) => t.id).sort();
  assert.deepEqual(ids.sort(), [trayA.id, trayB.id].sort());

  const lowerRes = await app.inject('GET', '/api/trays?serviceLine=ortho', null, { cookie });
  assert.equal(lowerRes.status, 200);
  assert.equal(lowerRes.body.trays.length, 0);
});

test('FR-010: an unrecognized status value yields zero matches rather than a 400', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?status=notarealstatus', null, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 0);
});

test('FR-010: combines text search with status and serviceLine filters using AND', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayA } = await seedTrays(app);
  const res = await app.inject(
    'GET',
    '/api/trays?text=Kit&serviceLine=Ortho&status=assembled',
    null,
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.trays.length, 1);
  assert.equal(res.body.trays[0].id, trayA.id);
});

test('FR-010: returns within 2 seconds for a catalog of 2,000 trays', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const trays = app.store.collection('trays');
  for (let i = 0; i < 2000; i += 1) {
    trays.insert({
      code: `TR-${String(i).padStart(5, '0')}`,
      name: `Tray ${i}`,
      serviceLine: i % 2 === 0 ? 'Ortho' : 'Neuro',
      method: 'Steam',
      wrapping: 'Wrap',
      status: 'assembled',
      sterileExpiryDate: null,
    });
  }
  const start = Date.now();
  const res = await app.inject('GET', '/api/trays?serviceLine=Ortho', null, { cookie });
  const elapsed = Date.now() - start;
  assert.equal(res.status, 200);
  assert.ok(elapsed < 2000, `expected under 2000ms, took ${elapsed}ms`);
});

test('FR-017: a sterile tray whose expiry date has passed displays as expired', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayC } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays', null, { cookie });
  const found = res.body.trays.find((t) => t.id === trayC.id);
  assert.equal(found.status, 'expired');
});

test('FR-017: searching status=expired matches a sterile tray past its expiry; status=sterile excludes it', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayB, trayC } = await seedTrays(app);

  const expiredRes = await app.inject('GET', '/api/trays?status=expired', null, { cookie });
  assert.deepEqual(
    expiredRes.body.trays.map((t) => t.id),
    [trayC.id]
  );

  const sterileRes = await app.inject('GET', '/api/trays?status=sterile', null, { cookie });
  assert.deepEqual(
    sterileRes.body.trays.map((t) => t.id),
    [trayB.id]
  );
});

test('FR-017: the stored tray status is never mutated by the expiry display computation', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayC } = await seedTrays(app);
  await app.inject('GET', '/api/trays', null, { cookie });
  const stored = app.store.collection('trays').get(trayC.id);
  assert.equal(stored.status, 'sterile');
});

test('FR-010: response trays contain the expected fields and a null sterileExpiryDate when absent', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayA } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays?text=TR-00001', null, { cookie });
  const tray = res.body.trays[0];
  assert.equal(tray.id, trayA.id);
  assert.equal(tray.code, 'TR-00001');
  assert.equal(tray.name, 'Hip Kit');
  assert.equal(tray.serviceLine, 'Ortho');
  assert.equal(tray.method, 'Steam');
  assert.equal(tray.wrapping, 'Wrap');
  assert.equal(tray.status, 'assembled');
  assert.equal(tray.sterileExpiryDate, null);
});

test('FR-010: with no filters supplied, all trays are returned', async () => {
  const app = await createApp();
  const cookie = await signedInCookie(app);
  const { trayA, trayB, trayC, trayD } = await seedTrays(app);
  const res = await app.inject('GET', '/api/trays', null, { cookie });
  const ids = res.body.trays.map((t) => t.id).sort();
  assert.deepEqual(ids, [trayA.id, trayB.id, trayC.id, trayD.id].sort());
});

// ---- UI pure helper tests ----

test('UI: STATUS_OPTIONS matches the exact specified list', () => {
  assert.deepEqual(STATUS_OPTIONS, [
    ['decontamination', 'Decontamination'],
    ['assembled', 'Assembled'],
    ['inLoad', 'In load'],
    ['sterile', 'Sterile'],
    ['issued', 'Issued'],
    ['needsRepair', 'Needs repair'],
    ['needsReprocessing', 'Needs reprocessing'],
    ['quarantined', 'Quarantined'],
    ['expired', 'Expired'],
  ]);
});

test('UI: buildQuery drops empty, null and undefined values and keeps the rest', () => {
  assert.deepEqual(buildQuery({ text: 'foo', status: '', serviceLine: null }), { text: 'foo' });
  assert.deepEqual(buildQuery({ text: '', status: undefined, serviceLine: '' }), {});
  assert.deepEqual(
    buildQuery({ text: 'abc', status: 'sterile', serviceLine: 'Ortho' }),
    { text: 'abc', status: 'sterile', serviceLine: 'Ortho' }
  );
});

test('UI: statusLabel returns the matching label or the raw value when unknown', () => {
  assert.equal(statusLabel('sterile'), 'Sterile');
  assert.equal(statusLabel('needsReprocessing'), 'Needs reprocessing');
  assert.equal(statusLabel('somethingUnknown'), 'somethingUnknown');
});

test('UI: statusBadgeClass maps statuses to the expected badge colour', () => {
  assert.equal(statusBadgeClass('sterile'), 'green');
  assert.equal(statusBadgeClass('expired'), 'red');
  assert.equal(statusBadgeClass('quarantined'), 'red');
  assert.equal(statusBadgeClass('needsRepair'), 'red');
  assert.equal(statusBadgeClass('needsReprocessing'), 'red');
  assert.equal(statusBadgeClass('issued'), 'accent');
  assert.equal(statusBadgeClass('inLoad'), 'accent');
  assert.equal(statusBadgeClass('decontamination'), '');
  assert.equal(statusBadgeClass('assembled'), '');
});

test('UI: formatExpiry returns an em-dash for falsy values and a formatted date otherwise', () => {
  assert.equal(formatExpiry(null), '—');
  assert.equal(formatExpiry(''), '—');
  const date = '2026-01-15T00:00:00.000Z';
  assert.equal(
    formatExpiry(date),
    new Date(date).toLocaleDateString(undefined, { dateStyle: 'medium' })
  );
});

test('FR-012/UI: renderEmptyState contains the exact empty-state message', () => {
  assert.ok(
    renderEmptyState().includes(
      'No trays match your search — clear the filters, or add a tray below.'
    )
  );
});

test('UI: renderLoading contains the exact loading message', () => {
  assert.ok(renderLoading().includes('Searching trays…'));
});

test('UI: renderRows returns an empty string for an empty array', () => {
  assert.equal(renderRows([]), '');
});

test('UI: renderRows renders each tray with its id, fields, status badge and formatted expiry', () => {
  const tray = {
    id: 'abc123',
    code: 'TR-00009',
    name: 'Spine Set',
    serviceLine: 'Neuro',
    method: 'ETO',
    wrapping: 'Container',
    status: 'quarantined',
    sterileExpiryDate: null,
  };
  const html = renderRows([tray]);
  assert.ok(html.includes('data-id="abc123"'));
  assert.ok(html.includes('TR-00009'));
  assert.ok(html.includes('Spine Set'));
  assert.ok(html.includes('Neuro'));
  assert.ok(html.includes('ETO'));
  assert.ok(html.includes('Container'));
  assert.ok(html.includes('class="badge red"'));
  assert.ok(html.includes('Quarantined'));
  assert.ok(html.includes('—'));
});

test('UI: renderRows reflects the sterile (green) badge for a sterile tray', () => {
  const tray = {
    id: 'xyz789',
    code: 'TR-00010',
    name: 'Knee Kit',
    serviceLine: 'Ortho',
    method: 'Steam',
    wrapping: 'Wrap',
    status: 'sterile',
    sterileExpiryDate: '2027-01-01T00:00:00.000Z',
  };
  const html = renderRows([tray]);
  assert.ok(html.includes('class="badge green"'));
  assert.ok(html.includes('Sterile'));
  assert.ok(
    html.includes(
      new Date(tray.sterileExpiryDate).toLocaleDateString(undefined, { dateStyle: 'medium' })
    )
  );
});

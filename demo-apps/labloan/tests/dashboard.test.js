import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { formatDate } from '../public/lib/ui.js';
import {
  buildDashboardQuery,
  renderUtilisationRows,
  renderCalibrationRows,
  renderTicketRows,
} from '../public/features/dashboard.js';

async function signInAs(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: hashPassword('password123'),
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const { cookie } = startSession(app.store, user.id);
  return { user, cookie };
}

// Monday 2026-11-09 and Tuesday 2026-11-10 are two consecutive weekdays.
const RANGE_START = '2026-11-09';
const RANGE_END = '2026-11-10';

test('FR-021 refuses the dashboard to a non-lab_manager role', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'researcher');
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
});

test('FR-021 refuses the dashboard to a signed-out request', async () => {
  const app = await createApp();
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    {}
  );
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('FR-021 rejects a range where endDate is before startDate', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_END}&endDate=${RANGE_START}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'endDate must be on or after startDate');
});

test('FR-021 rejects a request missing startDate or endDate', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const res = await app.inject(
    'GET',
    `/api/dashboard?endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'startDate and endDate are required');
});

test('FR-021 shows an item booked for 12 hours over a 2-weekday range as 75% utilisation', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const item = app.store.collection('equipment').insert({
    assetTag: 'EQ-1001',
    name: 'Centrifuge',
    status: 'available',
  });
  app.store.collection('bookings').insert({
    itemId: item.id,
    status: 'active',
    startTime: `${RANGE_START}T08:00:00.000Z`,
    endTime: `${RANGE_START}T20:00:00.000Z`,
  });
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 200);
  const entry = res.body.utilisation.find((u) => u.itemId === item.id);
  assert.ok(entry, 'expected a utilisation entry for the booked item');
  assert.equal(entry.bookedHours, 12);
  assert.equal(entry.percentage, 75);
  assert.equal(entry.assetTag, 'EQ-1001');
  assert.equal(entry.name, 'Centrifuge');
});

test('FR-021 excludes retired items from utilisation', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const retired = app.store.collection('equipment').insert({
    assetTag: 'EQ-2001',
    name: 'Retired scale',
    status: 'retired',
  });
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.ok(!res.body.utilisation.some((u) => u.itemId === retired.id));
});

test('FR-021 lists items with calibration overdue or due within 14 days, excluding items further out', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const now = Date.now();
  const overdueItem = app.store.collection('equipment').insert({
    assetTag: 'EQ-3001',
    name: 'Overdue item',
    status: 'available',
    calibrationDueDate: new Date(now - 24 * 60 * 60 * 1000).toISOString(),
  });
  const dueSoonItem = app.store.collection('equipment').insert({
    assetTag: 'EQ-3002',
    name: 'Due soon item',
    status: 'available',
    calibrationDueDate: new Date(now + 5 * 24 * 60 * 60 * 1000).toISOString(),
  });
  const notDueItem = app.store.collection('equipment').insert({
    assetTag: 'EQ-3003',
    name: 'Not due item',
    status: 'available',
    calibrationDueDate: new Date(now + 30 * 24 * 60 * 60 * 1000).toISOString(),
  });
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 200);
  const byItemId = Object.fromEntries(
    res.body.dueOrOverdueItems.map((i) => [i.itemId, i])
  );
  assert.equal(byItemId[overdueItem.id].status, 'Overdue');
  assert.equal(byItemId[dueSoonItem.id].status, 'Due soon');
  assert.ok(!byItemId[notDueItem.id]);
});

test('FR-021 lists only open and in_progress maintenance tickets', async () => {
  const app = await createApp();
  const { cookie } = await signInAs(app, 'lab_manager');
  const item = app.store.collection('equipment').insert({
    assetTag: 'EQ-4001',
    name: 'Microscope',
    status: 'available',
  });
  const openTicket = app.store.collection('maintenanceTickets').insert({
    itemId: item.id,
    reportedBy: 'alice',
    status: 'open',
  });
  const inProgressTicket = app.store.collection('maintenanceTickets').insert({
    itemId: item.id,
    reportedBy: 'bob',
    status: 'in_progress',
  });
  const closedTicket = app.store.collection('maintenanceTickets').insert({
    itemId: item.id,
    reportedBy: 'carol',
    status: 'closed',
  });
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie }
  );
  assert.equal(res.status, 200);
  const ticketIds = res.body.openTickets.map((t) => t.ticketId);
  assert.ok(ticketIds.includes(openTicket.id));
  assert.ok(ticketIds.includes(inProgressTicket.id));
  assert.ok(!ticketIds.includes(closedTicket.id));
});

test('FR-021 lists a ticket created via POST /api/tickets in openTickets', async () => {
  const app = await createApp();
  const { cookie: managerCookie } = await signInAs(app, 'lab_manager');
  const { cookie: researcherCookie } = await signInAs(app, 'researcher');
  const item = app.store.collection('equipment').insert({
    assetTag: 'EQ-5001',
    name: 'Spectrometer',
    status: 'available',
  });
  const ticketRes = await app.inject(
    'POST',
    '/api/tickets',
    { itemId: item.id },
    { cookie: researcherCookie }
  );
  assert.equal(ticketRes.status, 200);
  assert.ok(ticketRes.body.id);
  const res = await app.inject(
    'GET',
    `/api/dashboard?startDate=${RANGE_START}&endDate=${RANGE_END}`,
    undefined,
    { cookie: managerCookie }
  );
  assert.equal(res.status, 200);
  const ticketIds = res.body.openTickets.map((t) => t.ticketId);
  assert.ok(ticketIds.includes(ticketRes.body.id));
});

test('FR-021 buildDashboardQuery builds a startDate/endDate query string', () => {
  const query = buildDashboardQuery({ startDate: RANGE_START, endDate: RANGE_END });
  assert.equal(query, `startDate=${RANGE_START}&endDate=${RANGE_END}`);
});

test('FR-021 renderUtilisationRows shows the empty state when there are no bookings', () => {
  const output = renderUtilisationRows([]);
  assert.equal(
    output,
    '<tr><td colspan="3"><p class="empty">No bookings in this date range — utilisation is 0% for every item</p></td></tr>'
  );
});

test('FR-021 renderUtilisationRows shows the empty state when every item is at 0%', () => {
  const output = renderUtilisationRows([
    { itemId: 'i1', assetTag: 'EQ-1', name: 'Scale', bookedHours: 0, percentage: 0 },
  ]);
  assert.ok(output.includes('No bookings in this date range — utilisation is 0% for every item'));
});

test('FR-021 renderUtilisationRows renders item, booked hours and percentage', () => {
  const output = renderUtilisationRows([
    { itemId: 'i1', assetTag: 'EQ-1001', name: 'Centrifuge', bookedHours: 12, percentage: 75 },
  ]);
  assert.ok(output.includes('Centrifuge'));
  assert.ok(output.includes('12'));
  assert.ok(output.includes('75%'));
});

test('FR-021 renderCalibrationRows shows the empty state when there are no items', () => {
  const output = renderCalibrationRows([]);
  assert.equal(
    output,
    '<tr><td colspan="4"><p class="empty">No items due or overdue for calibration in this range</p></td></tr>'
  );
});

test('FR-021 renderCalibrationRows renders asset tag, name, due date and a badged status', () => {
  const dueDate = new Date().toISOString();
  const output = renderCalibrationRows([
    { itemId: 'i1', assetTag: 'EQ-3001', name: 'Overdue item', calibrationDueDate: dueDate, status: 'Overdue' },
  ]);
  assert.ok(output.includes('EQ-3001'));
  assert.ok(output.includes('Overdue item'));
  assert.ok(output.includes(formatDate(dueDate)));
  assert.match(output, /<span class="badge">[^<]*Overdue[^<]*<\/span>/);
});

test('FR-021 renderTicketRows shows the empty state when there are no open tickets', () => {
  const output = renderTicketRows([]);
  assert.equal(
    output,
    '<tr><td colspan="4"><p class="empty">No open maintenance tickets</p></td></tr>'
  );
});

test('FR-021 renderTicketRows renders the item asset tag, reporter, badged status and date', () => {
  const createdAt = new Date().toISOString();
  const output = renderTicketRows(
    [{ ticketId: 't1', itemId: 'eq1', reportedBy: 'alice', status: 'open', createdAt }],
    { eq1: { itemId: 'eq1', assetTag: 'EQ-4001', name: 'Microscope' } }
  );
  assert.ok(output.includes('EQ-4001'));
  assert.ok(output.includes('alice'));
  assert.match(output, /<span class="badge">[^<]*open[^<]*<\/span>/);
  assert.ok(output.includes(formatDate(createdAt)));
});

test('FR-021 renderTicketRows falls back to the raw itemId when the item is unknown', () => {
  const output = renderTicketRows(
    [{ ticketId: 't1', itemId: 'unknown-item', reportedBy: 'bob', status: 'in_progress', createdAt: new Date().toISOString() }],
    {}
  );
  assert.ok(output.includes('unknown-item'));
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

test('UR-011 PATCH /api/tickets/:id is registered and reachable', async () => {
  const app = await createApp();
  const users = app.store.collection('users');
  const tickets = app.store.collection('tickets');

  const tech = users.insert({
    email: 'tech@example.com',
    passwordHash: await hashPassword('password123'),
    role: 'technician',
  });

  const ticket = tickets.insert({
    itemId: 'equip-1',
    status: 'open',
    reportedBy: tech.id,
  });

  const { cookie } = await startSession(app.store, tech.id);

  const res = await app.inject('PATCH', '/api/tickets/' + ticket.id, { newStatus: 'in_progress' }, { cookie });

  assert.notEqual(res.status, 404);
});

// Smoke tests for the scaffold the Code Factory starts from. Feature tests follow the same pattern:
// build the app in memory with createApp() and call app.inject(method, path, body).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { createStore } from '../lib/store.js';
import { html } from '../public/lib/ui.js';

test('health endpoint responds', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/health');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { ok: true });
});

test('unknown routes return 404 with an error message', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/does-not-exist');
  assert.equal(res.status, 404);
  assert.match(res.body.error, /No route/);
});

test('store collections insert, filter, update and remove records', () => {
  const items = createStore().collection('items');
  const a = items.insert({ name: 'A', done: false });
  items.insert({ name: 'B', done: true });
  assert.ok(a.id);
  assert.equal(items.all({ done: false }).length, 1);
  assert.equal(items.update(a.id, { done: true }).done, true);
  assert.equal(items.remove(a.id), true);
  assert.equal(items.get(a.id), undefined);
});

test('html escapes interpolated values and nests its own results', () => {
  assert.equal(html`<b>${'<x>'}</b>`, '<b>&lt;x&gt;</b>');
  const items = ['<a>', 'b'].map(text => html`<li>${text}</li>`);
  assert.equal(html`<ul>${items}</ul>`, '<ul><li>&lt;a&gt;</li><li>b</li></ul>');
});

test('routes read request headers and cookies and can set response headers', async () => {
  const { createRouter, dispatch } = await import('../lib/router.js');
  const router = createRouter();
  router.post('/api/echo', (req, res) => { res.header('Set-Cookie', 'sid=abc; HttpOnly').header('Set-Cookie', 'theme=dark'); return { sid: req.cookies.sid, agent: req.headers['user-agent'] }; });
  const result = await dispatch(router, { method: 'POST', path: '/api/echo', headers: { Cookie: 'sid=old%20one', 'User-Agent': 'test' } });
  assert.deepEqual(result.body, { sid: 'old one', agent: 'test' });
  assert.deepEqual(result.headers['set-cookie'], ['sid=abc; HttpOnly', 'theme=dark']);
});

test('the shell shows one page per spec screen, built from the features that name it', async () => {
  const { arrange } = await import('../public/app.js');
  const screens = [{ id: 'tasks', title: 'Tasks', purpose: 'Add and track tasks.' }, { id: 'reports', title: 'Reports', purpose: '' }];
  const features = [
    { id: 'task-list', screen: 'tasks', title: 'Task list', order: 20 },
    { id: 'create-task', screen: 'tasks', title: 'New task', order: 10 },
    { id: 'settings', title: 'Settings', order: 5 },
  ];
  const pages = arrange(screens, features);
  // Reports has no feature yet, so no page; a feature with no screen gets a page of its own, after the spec's screens.
  assert.deepEqual(pages.map(p => [p.id, p.features.map(f => f.id)]), [['tasks', ['create-task', 'task-list']], ['settings', ['settings']]]);
  assert.equal(pages[0].purpose, 'Add and track tasks.');
});

test('a feature\'s own css applies inside its section only', async () => {
  const { scopedCss } = await import('../public/app.js');
  assert.equal(scopedCss('ticket-board', '.column { gap: 4px; }'), '.feature-ticket-board {\n.column { gap: 4px; }\n}\n');
  assert.equal(scopedCss('x', ''), '');
  assert.equal(scopedCss('a"}b', 'p{}'), '.feature-ab {\np{}\n}\n');
});

test('accounts: one password format, sessions by cookie, audit entries by store id', async () => {
  const { hashPassword, verifyPassword, startSession, sessionUser, endSession, audit } = await import('../lib/accounts.js');
  const store = createStore();
  const user = store.collection('users').insert({ email: 'a@example.com', passwordHash: hashPassword('correct horse') });
  assert.ok(verifyPassword('correct horse', user.passwordHash));
  assert.ok(!verifyPassword('wrong', user.passwordHash));
  const { token, cookie } = startSession(store, user.id);
  assert.match(cookie, /^sid=/);
  assert.equal(sessionUser(store, { cookies: { sid: token } }).id, user.id);
  assert.ok(endSession(store, { cookies: { sid: token } }));
  assert.equal(sessionUser(store, { cookies: { sid: token } }), undefined);
  const entry = audit(store, { actorId: user.id, entityType: 'user', entityId: user.id, action: 'update', before: { role: 'a' }, after: { role: 'b' } });
  assert.deepEqual(entry.changes, { role: { from: 'a', to: 'b' } });
});

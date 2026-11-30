// Supervisor creates user accounts; server enforces role access.
import { html, formData, formatDate } from '../lib/ui.js';

const ROLE_OPTIONS = [
  ['technician', 'Technician'],
  ['or_coordinator', 'OR Coordinator'],
  ['supervisor', 'Supervisor'],
  ['auditor', 'Auditor'],
];

function fieldError(errors, field) {
  return errors?.[field] ? html`<p class="error" data-error="${field}">${errors[field]}</p>` : '';
}

// FR-003: new account form, with the server's field-level errors shown in place
export function renderAccountsForm(errors = {}, values = {}) {
  return html`
    ${errors.general ? html`<p class="error" data-error="general">${errors.general}</p>` : ''}
    <form id="create-account-form">
      <div class="row">
        <label class="field">
          <span>Email</span>
          <input name="email" type="email" value="${values.email || ''}" required />
          ${fieldError(errors, 'email')}
        </label>
        <label class="field">
          <span>Password</span>
          <input name="password" type="password" required />
          ${fieldError(errors, 'password')}
        </label>
        <label class="field">
          <span>Role</span>
          <select name="role">
            ${ROLE_OPTIONS.map(([value, label]) => html`<option value="${value}">${label}</option>`)}
          </select>
          ${fieldError(errors, 'role')}
        </label>
      </div>
      <div class="row">
        <button class="btn primary">Create account</button>
      </div>
    </form>
  `;
}

// FR-003/FR-006: lists every account (active and inactive) so a supervisor can see who has access
export function renderAccountsTable(users = []) {
  if (users.length === 0) {
    return html`<p class="empty">No accounts yet beyond your own — create one above.</p>`;
  }
  return html`
    <table class="table">
      <thead>
        <tr><th>Email</th><th>Role</th><th>Active</th><th>Created at</th></tr>
      </thead>
      <tbody>
        ${users.map(u => html`<tr>
          <td>${u.email}</td>
          <td>${u.role}</td>
          <td>${u.active ? html`<span class="badge green">Active</span>` : html`<span class="badge red">Inactive</span>`}</td>
          <td>${formatDate(u.createdAt)}</td>
        </tr>`)}
      </tbody>
    </table>
  `;
}

export default {
  id: 'accounts-create',
  screen: 'accounts',
  title: 'User accounts',
  order: 10,
  async mount(element, ctx) {
    let users = [];
    let errors = {};
    let values = {};

    function render() {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <div>
              <h2>User accounts</h2>
              <p class="muted">Create a new account and see who has access.</p>
            </div>
          </div>
          ${renderAccountsForm(errors, values)}
          ${renderAccountsTable(users)}
        </div>
      `;
      element.querySelector('#create-account-form')?.addEventListener('submit', onCreate);
    }

    async function refresh() {
      const result = await ctx.api.get('/api/users');
      users = Array.isArray(result?.users) ? result.users : [];
      render();
    }

    async function onCreate(event) {
      event.preventDefault();
      const form = event.target;
      const data = formData(form);
      try {
        await ctx.api.post('/api/users', { email: data.email, password: data.password, role: data.role });
        ctx.toast('Account created', 'success');
        errors = {};
        values = {};
        ctx.events.emit('users:changed');
        await refresh();
      } catch (err) {
        values = { email: data.email, role: data.role };
        if (err.message === 'email already in use') errors = { email: err.message };
        else if (err.message === 'password must be at least 12 characters') errors = { password: err.message };
        else if (err.message.startsWith('role must be one of')) errors = { role: err.message };
        else errors = { general: err.message };
        render();
      }
    }

    const unsubscribe = ctx.events.on('users:changed', refresh);
    await refresh();

    return () => unsubscribe();
  },
};

// FR-004, FR-005, FR-007: Supervisor changes role, deactivates and reactivates an account.
import { html, raw, formData } from '../lib/ui.js';

const ROLE_OPTIONS = [
  ['technician', 'Technician'],
  ['or_coordinator', 'OR Coordinator'],
  ['supervisor', 'Supervisor'],
  ['auditor', 'Auditor'],
];

export function renderManageTable(users = []) {
  if (users.length === 0) return html`<p class="empty">No accounts to manage yet.</p>`;
  return html`<table class="table">
    <thead>
      <tr><th>Email</th><th>Role</th><th>Active</th><th>Actions</th></tr>
    </thead>
    <tbody>
      ${users.map(user => html`<tr data-user-row="${user.id}">
        <td>${user.email}</td>
        <td>${user.role}</td>
        <td>${user.active ? html`<span class="badge green">Active</span>` : html`<span class="badge red">Inactive</span>`}</td>
        <td class="row">
          <button class="btn ghost" data-action="change-role" data-id="${user.id}">Change role</button>
          ${user.active
            ? html`<button class="btn danger" data-action="deactivate" data-id="${user.id}">Deactivate</button>`
            : html`<button class="btn ghost" data-action="reactivate" data-id="${user.id}">Reactivate</button>`}
        </td>
      </tr>`)}
    </tbody>
  </table>`;
}

export function renderRoleForm(user, error = '') {
  return html`<form data-role-form="${user.id}">
    <select name="role">
      ${ROLE_OPTIONS.map(([value, label]) => raw(
        `<option value="${value}"${value === user.role ? ' selected' : ''}>${label}</option>`
      ))}
    </select>
    <button class="btn primary">Save role</button>
    ${error ? html`<p class="error" data-error="role">${error}</p>` : ''}
  </form>`;
}

export function renderDeactivateConfirm(userId) {
  return html`<div class="stack">
    <p>Deactivating this account will end any session they currently have open and block sign-in</p>
    <div class="row">
      <button class="btn danger" data-action="confirm-deactivate" data-id="${userId}">Deactivate</button>
      <button class="btn ghost" data-action="cancel-deactivate" data-id="${userId}">Cancel</button>
    </div>
  </div>`;
}

export default {
  id: 'accounts-manage',
  screen: 'accounts',
  title: 'Manage accounts',
  order: 20,
  async mount(element, ctx) {
    let users = [];

    function render() {
      element.innerHTML = html`<div class="card">
        <div class="section-head"><h2>Manage accounts</h2></div>
        ${renderManageTable(users)}
      </div>`;
    }

    async function refresh() {
      ({ users } = await ctx.api.get('/api/users'));
      render();
    }

    function actionsCellFor(id) {
      return element.querySelector(`[data-user-row="${id}"] td.row`);
    }

    element.addEventListener('click', async event => {
      const target = event.target.closest('[data-action]');
      if (!target) return;
      const { action, id } = target.dataset;
      const user = users.find(u => u.id === id);

      if (action === 'change-role') {
        const cell = actionsCellFor(id);
        if (cell && user) cell.innerHTML = renderRoleForm(user);
        return;
      }

      if (action === 'deactivate') {
        const cell = actionsCellFor(id);
        if (cell) cell.innerHTML = renderDeactivateConfirm(id);
        return;
      }

      if (action === 'cancel-deactivate') {
        render();
        return;
      }

      if (action === 'confirm-deactivate') {
        try {
          await ctx.api.post(`/api/users/${id}/deactivate`);
          ctx.toast('Account deactivated', 'success');
          ctx.events.emit('users:changed');
          await refresh();
        } catch (err) {
          ctx.toast(err.message, 'error');
          render();
        }
        return;
      }

      if (action === 'reactivate') {
        try {
          await ctx.api.post(`/api/users/${id}/reactivate`);
          ctx.toast('Account reactivated', 'success');
          ctx.events.emit('users:changed');
          await refresh();
        } catch (err) {
          ctx.toast(err.message, 'error');
        }
        return;
      }
    });

    element.addEventListener('submit', async event => {
      const form = event.target.closest('[data-role-form]');
      if (!form) return;
      event.preventDefault();
      const id = form.dataset.roleForm;
      const user = users.find(u => u.id === id);
      const { role } = formData(form);
      try {
        await ctx.api.patch(`/api/users/${id}/role`, { role });
        ctx.toast(`Role changed to ${role}`, 'success');
        ctx.events.emit('users:changed');
        await refresh();
      } catch (err) {
        const cell = actionsCellFor(id);
        if (cell && user) cell.innerHTML = renderRoleForm(user, err.message);
      }
    });

    await refresh();
    return ctx.events.on('users:changed', refresh);
  },
};

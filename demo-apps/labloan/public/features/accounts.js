// Account management: create accounts, change roles, deactivate accounts. Screen 'accounts'.
import { html, raw, formData, formatDate } from '../lib/ui.js';

export const VALID_ROLES = ['researcher', 'technician', 'lab_manager', 'auditor'];
const ROLE_LABELS = { researcher: 'Researcher', technician: 'Technician', lab_manager: 'Lab manager', auditor: 'Auditor' };

export function roleLabel(role) {
  return ROLE_LABELS[role] ?? role;
}

function roleEditor(user) {
  const options = VALID_ROLES.map(role => html`<option value="${role}"${role === user.role ? raw(' selected') : ''}>${roleLabel(role)}</option>`);
  return html`<select name="role">${options}</select> <button type="button" class="btn small primary" data-action="save-role" data-id="${user.id}">Save role</button>`;
}

function renderRow(user, editingRoleId) {
  const badge = user.active ? html`<span class="badge green">Active</span>` : html`<span class="badge red">Deactivated</span>`;
  const roleCell = editingRoleId === user.id
    ? roleEditor(user)
    : html`${roleLabel(user.role)} <button type="button" class="btn small ghost" data-action="edit-role" data-id="${user.id}">Change role</button>`;
  const deactivateCell = user.active
    ? html`<button type="button" class="btn small danger" data-action="deactivate" data-id="${user.id}">Deactivate</button>`
    : '';
  return html`<tr data-user-id="${user.id}">
    <td>${user.email}</td>
    <td>${roleCell}</td>
    <td>${badge}</td>
    <td>${formatDate(user.createdAt)}</td>
    <td>${deactivateCell}</td>
  </tr>`;
}

// FR-003: lists every account; empty state tells the lab manager what to do next.
export function renderUsersTable(users, { editingRoleId = null } = {}) {
  if (!users || users.length === 0) {
    return html`<p class="empty">No user accounts yet — create the first one above</p>`;
  }
  const rows = users.map(user => renderRow(user, editingRoleId));
  return html`<table class="table">
    <thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Created</th><th></th></tr></thead>
    <tbody>${rows}</tbody>
  </table>`;
}

function fieldFromMessage(message) {
  const lower = String(message || '').toLowerCase();
  if (lower.includes('email')) return 'email';
  if (lower.includes('password')) return 'password';
  if (lower.includes('role')) return 'role';
  return null;
}

export default {
  id: 'accounts',
  screen: 'accounts',
  title: 'User accounts',
  order: 10,
  css: `
    .confirm-dialog { border: none; border-radius: var(--radius); padding: var(--pad); background: var(--surface);
      color: var(--text); box-shadow: 0 4px 24px rgb(0 0 0 / 20%); max-width: 360px; }
    .confirm-dialog::backdrop { background: rgb(0 0 0 / 40%); }
    .confirm-dialog .row { display: flex; gap: var(--gap); justify-content: flex-end; margin-top: var(--gap); }
  `,
  async mount(element, ctx) {
    let users = [];
    let editingRoleId = null;

    element.innerHTML = html`
      <div class="card">
        <div class="section-head"><h2>New account</h2><p class="muted">Create a researcher, technician, lab manager or auditor account.</p></div>
        <p class="field-error form-error" hidden></p>
        <form id="create-account-form" class="stack">
          <div class="row">
            <label class="field">Email<input type="email" name="email" required></label>
            <label class="field">Password<input type="password" name="password" required></label>
            <label class="field">Role
              <select name="role">
                ${VALID_ROLES.map(role => html`<option value="${role}">${roleLabel(role)}</option>`)}
              </select>
            </label>
          </div>
          <div><button type="submit" class="btn primary">Create account</button></div>
        </form>
      </div>
      <div class="card">
        <div class="section-head"><h2>Users</h2><p class="muted">Change a user's role or deactivate their account.</p></div>
        <div id="users-table"></div>
      </div>
      <dialog id="deactivate-dialog" class="confirm-dialog">
        <p id="deactivate-dialog-text"></p>
        <div class="row">
          <button type="button" class="btn ghost" data-action="cancel-deactivate">Cancel</button>
          <button type="button" class="btn danger" data-action="confirm-deactivate">Confirm</button>
        </div>
      </dialog>
    `;

    const form = element.querySelector('#create-account-form');
    const formErrorEl = element.querySelector('.form-error');
    const tableHost = element.querySelector('#users-table');
    const dialog = element.querySelector('#deactivate-dialog');
    const dialogText = element.querySelector('#deactivate-dialog-text');
    let pendingDeactivateId = null;

    function clearFieldErrors() {
      form.querySelectorAll('.field-error').forEach(el => el.remove());
      formErrorEl.hidden = true;
      formErrorEl.textContent = '';
    }

    function showCreateError(message) {
      clearFieldErrors();
      const field = fieldFromMessage(message);
      if (field) {
        const input = form.querySelector(`[name="${field}"]`);
        const p = document.createElement('p');
        p.className = 'field-error';
        p.textContent = message;
        input.closest('.field').appendChild(p);
      } else {
        formErrorEl.hidden = false;
        formErrorEl.textContent = message;
      }
    }

    function renderTable() {
      tableHost.innerHTML = renderUsersTable(users, { editingRoleId });
    }

    async function refresh() {
      users = await ctx.api.get('/api/users');
      renderTable();
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      clearFieldErrors();
      const body = formData(form);
      try {
        await ctx.api.post('/api/users', body);
        ctx.toast('Account created for ' + body.email, 'success');
        form.reset();
        await refresh();
      } catch (err) {
        showCreateError(err.message);
      }
    });

    tableHost.addEventListener('click', async event => {
      const button = event.target.closest('button[data-action]');
      if (!button) return;
      const { action, id } = button.dataset;
      if (action === 'edit-role') {
        editingRoleId = id;
        renderTable();
      } else if (action === 'save-role') {
        const row = button.closest('tr');
        const role = row.querySelector('select[name="role"]').value;
        try {
          await ctx.api.patch(`/api/users/${id}/role`, { role });
          ctx.toast('Role updated', 'success');
          editingRoleId = null;
          await refresh();
        } catch (err) {
          const p = document.createElement('p');
          p.className = 'field-error';
          p.textContent = err.message;
          row.querySelector('select[name="role"]').closest('td').appendChild(p);
        }
      } else if (action === 'deactivate') {
        const row = button.closest('tr');
        const email = row.querySelector('td').textContent;
        pendingDeactivateId = id;
        dialogText.textContent = `Deactivate ${email}? They will no longer be able to sign in.`;
        dialog.showModal();
      }
    });

    dialog.addEventListener('close', () => { pendingDeactivateId = null; });
    dialog.querySelector('[data-action="cancel-deactivate"]').addEventListener('click', () => dialog.close());
    dialog.querySelector('[data-action="confirm-deactivate"]').addEventListener('click', async () => {
      const id = pendingDeactivateId;
      if (!id) return;
      try {
        await ctx.api.post(`/api/users/${id}/deactivate`, {});
        dialog.close();
        ctx.toast('Account deactivated — it can no longer sign in; its existing bookings are unaffected', 'success');
        await refresh();
      } catch (err) {
        dialog.close();
        ctx.toast(err.message, 'error');
      }
    });

    await refresh();
  },
};

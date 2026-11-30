import { html, formData } from '../lib/ui.js';

// FR-004: pure, DOM-free render of the reset-password form, safe to call under node --test.
export function renderResetForm({ users = [], selectedUserId = '', error = '' } = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Reset password</h2>
        <p>Set a new password for the selected user account.</p>
      </div>
      <form class="stack" id="password-reset-form">
        ${users.length === 0
          ? html`<p class="empty">No user accounts yet — create one first.</p>`
          : html`
            <label class="field">User
              <select name="userId">
                ${users.map(user => user.id === selectedUserId
                  ? html`<option value="${user.id}" selected>${user.email}</option>`
                  : html`<option value="${user.id}">${user.email}</option>`)}
              </select>
            </label>`}
        <label class="field">New password
          <input type="password" name="newPassword" placeholder="At least 12 characters">
          ${error ? html`<p class="field-error">${error}</p>` : ''}
        </label>
        <button type="submit" class="btn primary">Confirm reset</button>
      </form>
    </div>`;
}

export default {
  id: 'password-reset',
  screen: 'accounts',
  title: 'Reset password',
  order: 20,
  async mount(element, ctx) {
    let users = [];
    let selectedUserId = '';
    let error = '';
    let banner = '';

    function render() {
      element.innerHTML = renderResetForm({ users, selectedUserId, error });
      if (banner) {
        const card = element.querySelector('.card');
        const bannerEl = document.createElement('p');
        bannerEl.className = 'field-error';
        bannerEl.textContent = banner;
        card.insertBefore(bannerEl, card.firstChild);
      }
      bind();
    }

    function bind() {
      const select = element.querySelector('select[name="userId"]');
      if (select) {
        select.addEventListener('change', () => {
          selectedUserId = select.value;
          error = '';
          banner = '';
          render();
        });
      }
      const form = element.querySelector('#password-reset-form');
      if (!form) return;
      form.addEventListener('submit', async e => {
        e.preventDefault();
        const values = formData(form);
        const userId = values.userId || selectedUserId;
        try {
          await ctx.api.post('/api/users/' + userId + '/reset-password', { newPassword: values.newPassword });
          ctx.toast('Password reset — the user can sign in with the new password', 'success');
          error = '';
          banner = '';
          render();
        } catch (err) {
          // FR-004: show a newPassword-length error under the field itself; any other
          // refusal (e.g. a role refusal) is a top-of-card banner instead.
          if (/newPassword/i.test(err.message)) {
            error = err.message;
            banner = '';
          } else {
            error = '';
            banner = err.message;
          }
          render();
        }
      });
    }

    users = await ctx.api.get('/api/users');
    selectedUserId = users[0]?.id ?? '';
    render();
  },
};

// Sign in (email is enough in this toy app) so reviews are attributed to you, and sign out.
// Staff emails (see staff.config.json) get the staff role and the Staff tab's tools.
export default {
  id: 'account',
  title: 'Account',
  order: 20,
  async mount(el, ctx) {
    const { api, toast, html, events } = ctx;

    async function render() {
      let me = null;
      try { me = await api.get('/api/me'); } catch { me = null; }
      if (me) {
        el.innerHTML = html`<div class="card">
          <h2>Signed in</h2>
          <p><strong>${me.email}</strong> <span class="tag ${me.role === 'staff' ? 'warn' : ''}">${me.role}</span></p>
          ${me.role === 'staff' ? html`<p class="muted">You can manage the catalog and moderate reviews on the Staff tab.</p>` : ''}
          <button id="logout">Sign out</button>
        </div>`;
        el.querySelector('#logout').addEventListener('click', async () => {
          try { await api.post('/api/auth/logout'); toast('Signed out'); events.emit('auth:changed'); render(); }
          catch (e) { toast(e.message, 'error'); }
        });
      } else {
        el.innerHTML = html`<form id="login" class="card">
          <h2>Sign in</h2>
          <p class="muted">Enter your email to create an account or sign back in. Staff: admin@example.com</p>
          <input name="email" type="email" required placeholder="you@example.com" aria-label="Email">
          <button type="submit">Sign in</button>
        </form>`;
        el.querySelector('#login').addEventListener('submit', async e => {
          e.preventDefault();
          try {
            const res = await api.post('/api/auth/login', { email: e.target.email.value });
            toast('Welcome, ' + res.email + (res.role === 'staff' ? ' (staff)' : ''), 'success');
            events.emit('auth:changed');
            render();
          } catch (err) { toast(err.message, 'error'); }
        });
      }
    }

    await render();
  },
};

// Sign-in form and session summary for the account screen. order: 20 places this below TASK-001's
// signup module (order: 10), matching the spec's Sign up -> Sign in -> Session order.
import { html, formData } from '../lib/ui.js';

export function renderSignIn(error) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Sign in</h2>
        <p class="muted">Already have an account? Sign in below.</p>
      </div>
      <form data-signin-form class="stack">
        <label class="field">
          <span>Email</span>
          <input type="text" name="email" required />
        </label>
        <label class="field">
          <span>Password</span>
          <input type="password" name="password" required />
        </label>
        ${error?.message ? html`<p class="field-error">${error.message}</p>` : ''}
        <button type="submit" class="btn primary">Sign in</button>
      </form>
    </div>
  `;
}

export function renderSummary(session) {
  if (session?.signedIn) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Session</h2>
        </div>
        <p>Signed in as ${session.email} ${session.isStaff ? html`<span class="badge">Staff</span>` : ''}</p>
        <button type="button" data-signout class="btn ghost">Sign out</button>
      </div>
    `;
  }
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Session</h2>
      </div>
      <p>Not signed in</p>
      <p><a href="#">Sign up</a> &middot; <a href="#">Sign in</a></p>
    </div>
  `;
}

export default {
  id: 'sessions',
  screen: 'account',
  title: 'Sign in',
  order: 20,
  async mount(element, ctx) {
    let session;
    try {
      session = await ctx.api.get('/api/sessions/current');
    } catch {
      session = { signedIn: false, email: null, isStaff: false };
    }

    const render = (error) => {
      element.innerHTML = renderSignIn(error) + renderSummary(session);
      wire();
    };

    const wire = () => {
      const form = element.querySelector('[data-signin-form]');
      if (form) {
        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            const result = await ctx.api.post('/api/sessions', formData(form));
            ctx.toast('Signed in', 'success');
            ctx.events.emit('session', { signedIn: true, email: result.email, isStaff: result.isStaff });
            ctx.navigate('catalog');
          } catch (err) {
            render({ message: err.message });
          }
        });
      }
      const signOutBtn = element.querySelector('[data-signout]');
      if (signOutBtn) {
        signOutBtn.addEventListener('click', async () => {
          await ctx.api.del('/api/sessions');
          ctx.toast('Signed out', 'success');
          ctx.events.emit('session', { signedIn: false, email: null, isStaff: false });
          ctx.navigate('catalog');
        });
      }
    };

    render();
  },
};

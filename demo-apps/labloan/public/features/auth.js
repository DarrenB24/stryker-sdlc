// Sign-in screen: email/password form backed by POST /api/session.
import { html } from '../lib/ui.js';

// Pure render, safe to call outside the DOM (tested directly under node --test).
export function renderSignIn({ error } = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Sign in</h2>
      </div>
      <form class="stack" id="sign-in-form" novalidate>
        <div class="field">
          <label for="sign-in-email">Email</label>
          <input id="sign-in-email" name="email" type="email" autocomplete="username" required>
        </div>
        <div class="field">
          <label for="sign-in-password">Password</label>
          <input id="sign-in-password" name="password" type="password" autocomplete="current-password" required>
          ${error ? html`<p class="error">${error}</p>` : ''}
        </div>
        <button type="submit" class="btn primary">Sign in</button>
      </form>
      <p class="small">The first lab manager account signs in with the bootstrap email and password set in the server's startup configuration — see the README.</p>
    </div>
  `;
}

export default {
  id: 'auth',
  screen: 'sign-in',
  title: 'Sign in',
  order: 10,
  async mount(element, ctx) {
    const render = (state) => {
      element.innerHTML = renderSignIn(state);
      const form = element.querySelector('#sign-in-form');
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const email = form.elements.email.value;
        const password = form.elements.password.value;
        try {
          await ctx.api.post('/api/session', { email, password });
          ctx.navigate('catalog');
        } catch (err) {
          render({ error: err.message });
        }
      });
    };
    render();
  },
};

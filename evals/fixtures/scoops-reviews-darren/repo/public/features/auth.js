// Account tab: sign up, sign in, sign out, and showing the current identity.
import { html, formData } from '../lib/ui.js';

export function isValidEmail(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(email).trim());
}

export function renderAccountView(state) {
  if (state.signedIn) {
    const { member } = state;
    return html`
      <div class="card stack">
        <p>Signed in as ${member.displayName} (${member.isStaff ? 'Staff' : 'Member'})</p>
        <button id="signout-btn" class="btn primary" type="button">Sign Out</button>
      </div>
    `;
  }

  return html`
    <div class="grid">
      <form id="signup-form" class="card stack">
        <h3>Sign Up</h3>
        ${state.signupError ? html`<p class="badge error">${state.signupError}</p>` : ''}
        <label class="field">
          <span>Email</span>
          <input name="email" type="email" required>
        </label>
        <label class="field">
          <span>Password</span>
          <input name="password" type="password" required>
        </label>
        <label class="field">
          <span>Display name</span>
          <input name="displayName" type="text" required>
        </label>
        <button class="btn primary" type="submit">Sign Up</button>
      </form>
      <form id="signin-form" class="card stack">
        <h3>Sign In</h3>
        ${state.signinError ? html`<p class="badge error">${state.signinError}</p>` : ''}
        <label class="field">
          <span>Email</span>
          <input name="email" type="email" required>
        </label>
        <label class="field">
          <span>Password</span>
          <input name="password" type="password" required>
        </label>
        <button class="btn primary" type="submit">Sign In</button>
      </form>
    </div>
  `;
}

export default {
  id: 'auth',
  title: 'Account',
  order: 0,
  async mount(element, ctx) {
    let state = await ctx.api.get('/api/auth/me');

    const render = () => {
      element.innerHTML = renderAccountView(state);
      if (state.signedIn) {
        element.querySelector('#signout-btn').addEventListener('click', onSignOut);
      } else {
        element.querySelector('#signup-form').addEventListener('submit', onSignUp);
        element.querySelector('#signin-form').addEventListener('submit', onSignIn);
      }
    };

    async function onSignUp(event) {
      event.preventDefault();
      try {
        await ctx.api.post('/api/auth/signup', formData(event.target));
        ctx.toast('Account created.', 'success');
        ctx.events.emit('auth:changed');
        state = await ctx.api.get('/api/auth/me');
        render();
      } catch (err) {
        ctx.toast(err.message, 'error');
        state = { signedIn: false, signupError: err.message };
        render();
      }
    }

    async function onSignIn(event) {
      event.preventDefault();
      try {
        await ctx.api.post('/api/auth/signin', formData(event.target));
        ctx.toast('Signed in.', 'success');
        ctx.events.emit('auth:changed');
        state = await ctx.api.get('/api/auth/me');
        render();
      } catch (err) {
        ctx.toast(err.message, 'error');
        state = { signedIn: false, signinError: err.message };
        render();
      }
    }

    async function onSignOut() {
      await ctx.api.post('/api/auth/signout');
      ctx.toast('Signed out.', 'success');
      ctx.events.emit('auth:changed');
      state = { signedIn: false };
      render();
    }

    render();
  },
};

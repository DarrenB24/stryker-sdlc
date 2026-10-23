// Account tab: sign-up / sign-in forms, signed-in status and sign-out. Emits 'auth:changed' so
// other tabs can refresh their own signed-in view.
import { html, formData } from '../lib/ui.js';

export function validateSignup({ email, password, displayName }) {
  const errors = {};
  if (!email || !String(email).trim()) errors.email = 'Email is required';
  if (!password) errors.password = 'Password is required';
  else if (password.length < 8) errors.password = 'Password must be at least 8 characters';
  if (!displayName || !String(displayName).trim()) errors.displayName = 'Display name is required';
  else {
    const trimmed = String(displayName).trim();
    if (trimmed.length < 2 || trimmed.length > 30) errors.displayName = 'Display name must be between 2 and 30 characters';
  }
  return errors;
}

export function validateSignin({ email, password }) {
  const errors = {};
  if (!email || !String(email).trim()) errors.email = 'Email is required';
  if (!password) errors.password = 'Password is required';
  return errors;
}

function errorLine(message) {
  return message ? html`<p class="error">${message}</p>` : '';
}

export function renderAccount({ member, isStaff, signupErrors = {}, signinErrors = {} }) {
  if (member) {
    return html`
      <div class="card stack">
        <p>Signed in as ${member.displayName} ${isStaff ? html`<span class="badge">Staff</span>` : ''}</p>
        <button id="signout-button" class="btn">Sign Out</button>
      </div>
    `;
  }
  return html`
    <div class="grid">
      <form id="signup-form" class="card stack">
        <h3>Sign Up</h3>
        ${errorLine(signupErrors.form)}
        <div class="field">
          <label>Email</label>
          <input type="email" name="email" />
          ${errorLine(signupErrors.email)}
        </div>
        <div class="field">
          <label>Password</label>
          <input type="password" name="password" />
          ${errorLine(signupErrors.password)}
        </div>
        <div class="field">
          <label>Display name</label>
          <input type="text" name="displayName" />
          ${errorLine(signupErrors.displayName)}
        </div>
        <button type="submit" class="btn primary">Sign Up</button>
      </form>
      <form id="signin-form" class="card stack">
        <h3>Sign In</h3>
        ${errorLine(signinErrors.form)}
        <div class="field">
          <label>Email</label>
          <input type="email" name="email" />
          ${errorLine(signinErrors.email)}
        </div>
        <div class="field">
          <label>Password</label>
          <input type="password" name="password" />
          ${errorLine(signinErrors.password)}
        </div>
        <button type="submit" class="btn primary">Sign In</button>
      </form>
    </div>
  `;
}

export default {
  id: 'auth',
  title: 'Account',
  order: 10,
  async mount(element, ctx) {
    let state = { member: null, isStaff: false, signupErrors: {}, signinErrors: {} };

    const render = () => {
      element.innerHTML = renderAccount(state);
      wire();
    };

    const wire = () => {
      const signupForm = element.querySelector('#signup-form');
      const signinForm = element.querySelector('#signin-form');
      const signoutButton = element.querySelector('#signout-button');

      signupForm?.addEventListener('submit', async e => {
        e.preventDefault();
        const body = formData(signupForm);
        const errors = validateSignup(body);
        if (Object.keys(errors).length) {
          state = { ...state, signupErrors: errors };
          render();
          return;
        }
        try {
          const { member } = await ctx.api.post('/api/auth/signup', body);
          const me = await ctx.api.get('/api/auth/me');
          state = { ...state, member: me.member, isStaff: me.isStaff, signupErrors: {} };
          render();
          ctx.toast(`Welcome, ${member.displayName}!`, 'success');
          ctx.events.emit('auth:changed', { member: me.member, isStaff: me.isStaff });
        } catch (err) {
          state = { ...state, signupErrors: { form: err.message } };
          render();
          ctx.toast(err.message, 'error');
        }
      });

      signinForm?.addEventListener('submit', async e => {
        e.preventDefault();
        const body = formData(signinForm);
        const errors = validateSignin(body);
        if (Object.keys(errors).length) {
          state = { ...state, signinErrors: errors };
          render();
          return;
        }
        try {
          const { member } = await ctx.api.post('/api/auth/signin', body);
          const me = await ctx.api.get('/api/auth/me');
          state = { ...state, member: me.member, isStaff: me.isStaff, signinErrors: {} };
          render();
          ctx.toast(`Welcome back, ${member.displayName}!`, 'success');
          ctx.events.emit('auth:changed', { member: me.member, isStaff: me.isStaff });
        } catch (err) {
          state = { ...state, signinErrors: { form: err.message } };
          render();
          ctx.toast(err.message, 'error');
        }
      });

      signoutButton?.addEventListener('click', async () => {
        await ctx.api.post('/api/auth/signout');
        state = { member: null, isStaff: false, signupErrors: {}, signinErrors: {} };
        render();
        ctx.events.emit('auth:changed', { member: null, isStaff: false });
      });
    };

    const me = await ctx.api.get('/api/auth/me');
    state = { ...state, member: me.member, isStaff: me.isStaff };
    render();
  },
};

// Sign in / sign out. See routes/auth-signin.js for the matching API.
import { html, formData } from '../lib/ui.js';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validate({ email, password }) {
  const errors = {};
  if (!email || !EMAIL_RE.test(email)) errors.email = 'Enter a valid email address';
  if (!password) errors.password = 'Password is required';
  return errors;
}

export function mapSignInError(message) {
  if (message === 'Incorrect email or password') return { field: 'password', text: 'Incorrect email or password' };
  if (message === 'Account is deactivated') return { field: 'form', text: 'This account has been deactivated — contact your supervisor' };
  if (message === 'Account locked, try again in 15 minutes') return { field: 'form', text: 'Account locked after 5 failed attempts — try again in 15 minutes' };
  return { field: 'form', text: message };
}

function render(element, ctx, { errors = {}, formError = '' } = {}) {
  element.innerHTML = html`
    <div class="card">
      <div class="section-head">
        <h2>Sign in</h2>
        <p class="muted">Sign in to reach SterileTrack.</p>
      </div>
      ${formError ? html`<p class="field-error">${formError}</p>` : ''}
      <form id="sign-in-form" class="stack">
        <label class="field">
          Email
          <input id="sign-in-email" name="email" type="email" autocomplete="username">
          ${errors.email ? html`<p class="field-error">${errors.email}</p>` : ''}
        </label>
        <label class="field">
          Password
          <input id="sign-in-password" name="password" type="password" autocomplete="current-password">
          ${errors.password ? html`<p class="field-error">${errors.password}</p>` : ''}
        </label>
        <button class="btn primary" type="submit">Sign in</button>
      </form>
    </div>
  `;
  const form = element.querySelector('#sign-in-form');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const values = formData(form);
    const nextErrors = validate(values);
    if (Object.keys(nextErrors).length) {
      render(element, ctx, { errors: nextErrors });
      return;
    }
    try {
      const result = await ctx.api.post('/api/auth/sign-in', values);
      ctx.navigate(result.user.role === 'supervisor' ? 'dashboard' : 'trays');
    } catch (err) {
      const mapped = mapSignInError(err.message);
      if (mapped.field === 'password') render(element, ctx, { errors: { password: mapped.text } });
      else render(element, ctx, { formError: mapped.text });
    }
  });
}

function ensureSignOutAction(ctx) {
  const tabs = document.getElementById('tabs');
  if (!tabs || document.getElementById('auth-signout-action')) return;
  const button = document.createElement('button');
  button.id = 'auth-signout-action';
  button.className = 'btn ghost';
  button.type = 'button';
  button.textContent = 'Sign out';
  button.addEventListener('click', async () => {
    try { await ctx.api.post('/api/auth/sign-out'); } catch { /* already signed out */ }
    ctx.navigate('sign-in');
  });
  tabs.appendChild(button);
}

export default {
  id: 'auth-signin',
  screen: 'sign-in',
  title: 'Sign in',
  order: 10,
  async mount(element, ctx) {
    render(element, ctx);
    ensureSignOutAction(ctx);
  },
};

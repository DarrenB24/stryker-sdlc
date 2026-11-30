// Sign up form on the 'account' screen. Calls POST /api/accounts and relies on the session cookie
// the server sets; no DOM access at import time, so renderForm/fieldForError are testable under node --test.
import { html, formData } from '../lib/ui.js';

// FR-001: the password error belongs under Password; every other server message belongs under Email.
export function fieldForError(message) {
  return message === 'Password must be at least 8 characters' ? 'password' : 'email';
}

export function renderForm(errors = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Sign up</h2>
        <p class="muted">Create an account to write reviews.</p>
      </div>
      <form class="stack" data-signup-form>
        <label class="field">
          <span>Email</span>
          <input type="text" name="email" required>
          ${errors.email ? html`<p class="field-error" data-field="email">${errors.email}</p>` : ''}
        </label>
        <label class="field">
          <span>Password</span>
          <input type="password" name="password" required>
          <span class="hint">at least 8 characters</span>
          ${errors.password ? html`<p class="field-error" data-field="password">${errors.password}</p>` : ''}
        </label>
        <button type="submit" class="btn primary">Create account</button>
      </form>
    </div>
  `;
}

export default {
  id: 'signup',
  screen: 'account',
  title: 'Sign up',
  order: 10,
  async mount(element, ctx) {
    const render = errors => {
      element.innerHTML = renderForm(errors);
      element.querySelector('[data-signup-form]').addEventListener('submit', onSubmit);
    };
    const onSubmit = async event => {
      event.preventDefault();
      const { email, password } = formData(event.target);
      try {
        await ctx.api.post('/api/accounts', { email, password });
        ctx.toast('Welcome!', 'success');
        ctx.navigate('catalog');
      } catch (err) {
        render({ [fieldForError(err.message)]: err.message });
      }
    };
    render({});
  },
};

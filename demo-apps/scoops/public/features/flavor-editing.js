// Staff add/edit flavors (FR-009, FR-010).
import { html, formData } from '../lib/ui.js';

function fieldError(message) {
  return message ? html`<div class="field-error">${message}</div>` : '';
}

export function renderAddForm(errors = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h3>Add a new flavor</h3>
        <p class="hint">Create a new flavor for the catalog.</p>
      </div>
      <form data-add-flavor-form>
        <div class="field">
          <label for="flavor-name">Name</label>
          <input type="text" id="flavor-name" name="name" />
          ${fieldError(errors.name)}
        </div>
        <div class="field">
          <label for="flavor-description">Description</label>
          <textarea id="flavor-description" name="description"></textarea>
          ${fieldError(errors.description)}
        </div>
        <div class="field">
          <label for="flavor-tags">Tags (comma-separated)</label>
          <input type="text" id="flavor-tags" name="tags" />
        </div>
        <div class="toolbar">
          <button type="submit" class="btn primary">Add flavor</button>
        </div>
      </form>
    </div>
  `;
}

export function renderEditForm(flavor, errors = {}) {
  const tags = Array.isArray(flavor.tags) ? flavor.tags.join(', ') : '';
  return html`
    <div class="card">
      <div class="section-head">
        <h3>Edit flavor</h3>
      </div>
      <form data-edit-flavor-form data-id="${flavor.id}">
        <div class="field">
          <label for="edit-flavor-name">Name</label>
          <input type="text" id="edit-flavor-name" name="name" value="${flavor.name}" />
          ${fieldError(errors.name)}
        </div>
        <div class="field">
          <label for="edit-flavor-description">Description</label>
          <textarea id="edit-flavor-description" name="description">${flavor.description}</textarea>
          ${fieldError(errors.description)}
        </div>
        <div class="field">
          <label for="edit-flavor-tags">Tags (comma-separated)</label>
          <input type="text" id="edit-flavor-tags" name="tags" value="${tags}" />
        </div>
        <div class="toolbar">
          <button type="submit" class="btn primary">Save changes</button>
          <button type="button" data-cancel-edit>Cancel</button>
        </div>
      </form>
    </div>
  `;
}

function errorsFromMessage(message) {
  const lower = message.toLowerCase();
  if (lower.includes('description')) return { description: message };
  return { name: message };
}

export default {
  id: 'flavor-editing',
  screen: 'catalog',
  title: 'Add a new flavor',
  order: 30,
  async mount(element, ctx) {
    let session;
    try {
      session = await ctx.api.get('/api/sessions/current');
    } catch {
      session = { signedIn: false, isStaff: false };
    }
    if (!session.isStaff) {
      element.innerHTML = '';
      return;
    }

    function renderAdd(errors = {}) {
      element.innerHTML = renderAddForm(errors);
      wireAdd();
    }

    function wireAdd() {
      const form = element.querySelector('[data-add-flavor-form]');
      form.addEventListener('submit', async e => {
        e.preventDefault();
        try {
          await ctx.api.post('/api/flavors', formData(form));
          ctx.toast('Flavor added', 'success');
          ctx.events.emit('flavors:changed');
          renderAdd();
        } catch (err) {
          renderAdd(errorsFromMessage(err.message));
        }
      });
    }

    function renderEdit(flavor, errors = {}) {
      element.innerHTML = renderEditForm(flavor, errors);
      wireEdit(flavor);
    }

    function wireEdit(flavor) {
      const form = element.querySelector('[data-edit-flavor-form]');
      form.addEventListener('submit', async e => {
        e.preventDefault();
        try {
          await ctx.api.put('/api/flavors/' + flavor.id, formData(form));
          ctx.toast('Flavor updated', 'success');
          ctx.events.emit('flavors:changed');
          renderAdd();
        } catch (err) {
          renderEdit(flavor, errorsFromMessage(err.message));
        }
      });
      element.querySelector('[data-cancel-edit]').addEventListener('click', () => renderAdd());
    }

    renderAdd();

    ctx.events.on('flavor:edit-request', ({ flavor }) => {
      renderEdit(flavor);
    });
  },
};

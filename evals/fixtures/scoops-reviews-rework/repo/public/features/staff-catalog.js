// Staff-only flavor catalog management and tag vocabulary.
import { html } from '../lib/ui.js';

export function renderStaffFlavorsTable(flavors) {
  if (flavors.length === 0) {
    return html`<div class="card empty"><p>No flavors yet.</p></div>`;
  }
  return html`
    <table class="table">
      <thead>
        <tr><th>Name</th><th>Description</th><th>Tags</th><th>Status</th><th>Actions</th></tr>
      </thead>
      <tbody>
        ${flavors.map(flavor => html`
          <tr data-id="${flavor.id}">
            <td>${flavor.name}</td>
            <td>${flavor.description}</td>
            <td>${flavor.tags.map(tag => html`<span class="badge">${tag}</span>`)}</td>
            <td><span class="badge">${flavor.status}</span></td>
            <td class="row">
              <button class="btn" type="button" data-action="edit-flavor" data-id="${flavor.id}">Edit</button>
              ${flavor.status === 'active'
                ? html`<button class="btn" type="button" data-action="archive-flavor" data-id="${flavor.id}">Archive</button>`
                : ''}
            </td>
          </tr>
        `)}
      </tbody>
    </table>
  `;
}

export function renderAddFlavorForm(tags) {
  return html`
    <form id="add-flavor-form" class="stack">
      <div class="field">
        <label for="add-flavor-name">Name</label>
        <input id="add-flavor-name" name="name" type="text">
      </div>
      <div class="field">
        <label for="add-flavor-description">Description</label>
        <textarea id="add-flavor-description" name="description"></textarea>
      </div>
      <div class="field">
        <label>Tags</label>
        <div class="row">
          ${tags.map(tag => html`
            <label class="row">
              <input type="checkbox" name="tags" value="${tag.name}">
              ${tag.name}
            </label>
          `)}
        </div>
      </div>
      <button class="btn primary" type="submit">Add Flavor</button>
    </form>
  `;
}

export function renderEditFlavorForm(flavor, tags) {
  return html`
    <form class="stack" data-id="${flavor.id}">
      <div class="field">
        <label>Name</label>
        <input name="name" type="text" value="${flavor.name}">
      </div>
      <div class="field">
        <label>Description</label>
        <textarea name="description">${flavor.description}</textarea>
      </div>
      <div class="field">
        <label>Tags</label>
        <div class="row">
          ${tags.map(tag => html`
            <label class="row">
              <input type="checkbox" name="tags" value="${tag.name}" ${flavor.tags.includes(tag.name) ? 'checked' : ''}>
              ${tag.name}
            </label>
          `)}
        </div>
      </div>
      <button class="btn primary" type="button" data-action="save-flavor" data-id="${flavor.id}">Save</button>
    </form>
  `;
}

export function renderAddTagForm() {
  return html`
    <form id="add-tag-form" class="row">
      <div class="field">
        <label for="add-tag-name">New tag</label>
        <input id="add-tag-name" name="name" type="text">
      </div>
      <button class="btn primary" type="submit">Add Tag</button>
    </form>
  `;
}

export function renderStaffCatalog({ isStaff, flavors = [], tags = [], editingId = null, errors = {} }) {
  if (!isStaff) {
    return html`<div class="card"><p>Staff access required</p></div>`;
  }
  const editing = editingId !== null ? flavors.find(f => f.id === editingId) : null;
  return html`
    <div class="stack">
      <div class="card">
        <h2>Flavors</h2>
        ${renderStaffFlavorsTable(flavors)}
        ${editing ? renderEditFlavorForm(editing, tags) : ''}
      </div>
      <div class="card">
        <h2>Add Flavor</h2>
        ${errors.addFlavor ? html`<p class="error">${errors.addFlavor}</p>` : ''}
        ${renderAddFlavorForm(tags)}
      </div>
      <div class="card">
        <h2>Tags</h2>
        ${errors.addTag ? html`<p class="error">${errors.addTag}</p>` : ''}
        ${renderAddTagForm()}
      </div>
      ${errors.editFlavor ? html`<p class="error">${errors.editFlavor}</p>` : ''}
    </div>
  `;
}

export default {
  id: 'staff-catalog',
  title: 'Staff: Flavors',
  order: 20,
  async mount(element, ctx) {
    const { api, toast } = ctx;
    const listeners = [];
    const on = (el, type, fn) => { el.addEventListener(type, fn); listeners.push(() => el.removeEventListener(type, fn)); };

    let me;
    try {
      me = await api.get('/api/auth/me');
    } catch (err) {
      toast(err.message, 'error');
      me = { member: null, isStaff: false };
    }

    if (!me.isStaff) {
      element.innerHTML = renderStaffCatalog({ isStaff: false });
      return () => {};
    }

    const state = { flavors: [], tags: [], editingId: null, errors: {} };

    async function load() {
      const [{ flavors }, { tags }] = await Promise.all([
        api.get('/api/staff-catalog/flavors'),
        api.get('/api/catalog/tags'),
      ]);
      state.flavors = flavors;
      state.tags = tags;
    }

    function render() {
      element.innerHTML = renderStaffCatalog(state);
      wire();
    }

    function selectedTags(form) {
      return [...form.querySelectorAll('input[name="tags"]:checked')].map(input => input.value);
    }

    function wire() {
      const addFlavorForm = element.querySelector('#add-flavor-form');
      if (addFlavorForm) {
        on(addFlavorForm, 'submit', async event => {
          event.preventDefault();
          const name = addFlavorForm.querySelector('[name="name"]').value;
          const description = addFlavorForm.querySelector('[name="description"]').value;
          const tags = selectedTags(addFlavorForm);
          try {
            await api.post('/api/staff-catalog/flavors', { name, description, tags });
            state.errors.addFlavor = undefined;
            await load();
            toast('Flavor added', 'success');
            render();
          } catch (err) {
            state.errors.addFlavor = err.message;
            toast(err.message, 'error');
            render();
          }
        });
      }

      for (const button of element.querySelectorAll('[data-action="edit-flavor"]')) {
        on(button, 'click', () => {
          state.editingId = button.dataset.id;
          render();
        });
      }

      const saveButton = element.querySelector('[data-action="save-flavor"]');
      if (saveButton) {
        on(saveButton, 'click', async () => {
          const form = saveButton.closest('form');
          const id = saveButton.dataset.id;
          const name = form.querySelector('[name="name"]').value;
          const description = form.querySelector('[name="description"]').value;
          const tags = selectedTags(form);
          try {
            await api.put(`/api/staff-catalog/flavors/${id}`, { name, description, tags });
            state.errors.editFlavor = undefined;
            state.editingId = null;
            await load();
            toast('Flavor updated', 'success');
            render();
          } catch (err) {
            state.errors.editFlavor = err.message;
            toast(err.message, 'error');
            render();
          }
        });
      }

      for (const button of element.querySelectorAll('[data-action="archive-flavor"]')) {
        on(button, 'click', async () => {
          try {
            await api.post(`/api/staff-catalog/flavors/${button.dataset.id}/archive`);
            await load();
            toast('Flavor archived', 'success');
            render();
          } catch (err) {
            toast(err.message, 'error');
          }
        });
      }

      const addTagForm = element.querySelector('#add-tag-form');
      if (addTagForm) {
        on(addTagForm, 'submit', async event => {
          event.preventDefault();
          const name = addTagForm.querySelector('[name="name"]').value;
          try {
            await api.post('/api/staff-catalog/tags', { name });
            state.errors.addTag = undefined;
            await load();
            toast('Tag added', 'success');
            render();
          } catch (err) {
            state.errors.addTag = err.message;
            toast(err.message, 'error');
            render();
          }
        });
      }
    }

    try {
      await load();
    } catch (err) {
      toast(err.message, 'error');
    }
    render();

    return () => { for (const off of listeners) off(); };
  },
};

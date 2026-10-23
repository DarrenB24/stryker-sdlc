// Flavor catalog tab: browse/search/filter/sort, detail view, staff create/edit/archive.
import { html, api, formData, events } from '../lib/ui.js';

const MIN_RATING_OPTIONS = ['1', '2', '3', '4', '5'];
const SORT_OPTIONS = [
  { value: 'rating', label: 'Rating' },
  { value: 'popularity', label: 'Popularity' },
];

export function formatRating(avgRating, reviewCount) {
  if (avgRating === null) return 'No ratings yet';
  const noun = reviewCount === 1 ? 'review' : 'reviews';
  return `${avgRating.toFixed(1)} ★ (${reviewCount} ${noun})`;
}

export function renderFlavorCard(flavor) {
  return html`
    <div class="card stack" data-id="${flavor.id}">
      <h3>${flavor.name}</h3>
      <p>${flavor.description}</p>
      <div class="row">
        ${flavor.tags.map(tag => html`<span class="badge">${tag}</span>`)}
      </div>
      <p class="muted">${formatRating(flavor.avgRating, flavor.reviewCount)}</p>
    </div>
  `;
}

export function renderFilterBar({ tags = [], q = '', selectedTags = [], minRating = '', sort = 'rating' } = {}) {
  return html`
    <div class="card stack">
      <div class="row">
        <label class="field">
          <span>Search</span>
          <input id="search-input" name="q" type="text" value="${q || ''}" placeholder="Search flavors">
        </label>
        <label class="field">
          <span>Minimum rating</span>
          <select name="minRating" id="min-rating-select">
            <option value="" ${minRating === '' ? 'selected' : ''}>Any</option>
            ${MIN_RATING_OPTIONS.map(value => html`<option value="${value}" ${minRating === value ? 'selected' : ''}>${value}</option>`)}
          </select>
        </label>
        <label class="field">
          <span>Sort by</span>
          <select name="sort" id="sort-select">
            ${SORT_OPTIONS.map(opt => html`<option value="${opt.value}" ${sort === opt.value ? 'selected' : ''}>${opt.label}</option>`)}
          </select>
        </label>
      </div>
      <div class="row">
        ${tags.map(tag => html`
          <label class="field" style="flex-direction:row;align-items:center;gap:6px;">
            <input type="checkbox" name="tags" value="${tag}" ${selectedTags.includes(tag) ? 'checked' : ''}>
            <span>${tag}</span>
          </label>
        `)}
      </div>
    </div>
  `;
}

export function renderCatalogState(state) {
  if (state.status === 'loading') {
    return html`<div class="card empty"><div class="spinner"></div><p class="muted">Loading flavors…</p></div>`;
  }
  if (state.status === 'error') {
    return html`
      <div class="card error stack">
        <p>Unable to load flavors right now. Please try again.</p>
        <button id="retry-btn" class="btn" type="button">Retry</button>
      </div>
    `;
  }
  if (state.status === 'empty') {
    const message = state.filtersActive
      ? 'No flavors match your search yet. Try a different search or clear your filters.'
      : 'No flavors in the catalog yet. Add the first one to get started.';
    return html`<div class="card empty"><p>${message}</p></div>`;
  }
  return html`<div class="grid">${state.flavors.map(f => renderFlavorCard(f))}</div>`;
}

export function renderFlavorDetail(flavor, { isStaff = false } = {}) {
  return html`
    <div class="card stack">
      <h3>${flavor.name}</h3>
      <p>${flavor.description}</p>
      <div class="row">
        ${flavor.tags.map(tag => html`<span class="badge">${tag}</span>`)}
      </div>
      <p class="muted">${formatRating(flavor.avgRating, flavor.reviewCount)}</p>
      <div class="stack">
        ${flavor.reviews.map(review => html`
          <div class="card stack">
            <div class="row spread">
              <strong>${review.authorDisplayName}</strong>
              <span>${review.rating} ★</span>
              ${isStaff && review.status === 'hidden' ? html`<span class="badge amber">hidden</span>` : ''}
            </div>
            <p>${review.text}</p>
          </div>
        `)}
      </div>
    </div>
  `;
}

export function renderFlavorForm({ tagOptions = [], values = {}, errors = {} } = {}) {
  return html`
    <form id="flavor-form" class="card stack">
      <label class="field">
        <span>Name</span>
        <input name="name" type="text" value="${values.name || ''}">
        ${errors.name ? html`<span class="badge red">${errors.name}</span>` : ''}
      </label>
      <label class="field">
        <span>Description</span>
        <textarea name="description">${values.description || ''}</textarea>
        ${errors.description ? html`<span class="badge red">${errors.description}</span>` : ''}
      </label>
      <div class="row">
        ${tagOptions.map(tag => html`
          <label class="field" style="flex-direction:row;align-items:center;gap:6px;">
            <input type="checkbox" name="tags" value="${tag}" ${(values.tags || []).includes(tag) ? 'checked' : ''}>
            <span>${tag}</span>
          </label>
        `)}
      </div>
      ${errors.tags ? html`<span class="badge red">${errors.tags}</span>` : ''}
      <button class="btn primary" type="submit">Save</button>
    </form>
  `;
}

function collectFormValues(form) {
  const data = formData(form);
  const tags = Array.from(form.querySelectorAll('input[name="tags"]:checked')).map(el => el.value);
  return { name: data.name, description: data.description, tags };
}

function collectFilterValues(element) {
  const q = element.querySelector('#search-input')?.value || '';
  const selectedTags = Array.from(element.querySelectorAll('input[name="tags"]:checked')).map(el => el.value);
  const minRating = element.querySelector('#min-rating-select')?.value || '';
  const sort = element.querySelector('#sort-select')?.value || 'rating';
  return { q, selectedTags, minRating, sort };
}

function classifyFlavorError(message) {
  if (message === 'Name is required.') return { name: message };
  if (message === 'Description is required.') return { description: message };
  if (message === 'Select at least one tag.' || message === 'One or more selected tags are not valid.') return { tags: message };
  return { name: message };
}

export default {
  id: 'flavors',
  title: 'Flavors',
  order: 10,
  async mount(element, ctx) {
    let tags = [];
    let auth = { signedIn: false, isStaff: false };
    let filters = { q: '', selectedTags: [], minRating: '', sort: 'rating' };
    let catalogState = { status: 'loading' };
    let showAddForm = false;
    let addFormErrors = {};
    let openId = null;
    let detailFlavor = null;
    let editingId = null;
    let editErrors = {};

    const isFiltersActive = () => Boolean(filters.q || filters.selectedTags.length || filters.minRating);

    async function loadFlavors() {
      catalogState = { status: 'loading' };
      renderAll();
      try {
        const params = new URLSearchParams();
        if (filters.q) params.set('q', filters.q);
        if (filters.selectedTags.length) params.set('tags', filters.selectedTags.join(','));
        if (filters.minRating) params.set('minRating', filters.minRating);
        if (filters.sort) params.set('sort', filters.sort);
        const query = params.toString();
        const flavors = await ctx.api.get('/api/flavors' + (query ? `?${query}` : ''));
        catalogState = flavors.length ? { status: 'ready', flavors } : { status: 'empty', filtersActive: isFiltersActive() };
      } catch {
        catalogState = { status: 'error' };
      }
      renderAll();
    }

    async function refreshAuth() {
      auth = await ctx.api.get('/api/auth/me');
    }

    function renderCardSection(flavor) {
      const parts = [renderFlavorCard(flavor)];
      if (auth.isStaff) {
        parts.push(html`
          <div class="row" data-staff-controls="${flavor.id}">
            <button class="btn edit-btn" type="button" data-id="${flavor.id}">Edit</button>
            <button class="btn danger archive-btn" type="button" data-id="${flavor.id}">Archive</button>
          </div>
        `);
      }
      if (editingId === flavor.id) {
        parts.push(renderFlavorForm({ tagOptions: tags, values: flavor, errors: editErrors }));
      } else if (openId === flavor.id) {
        parts.push(detailFlavor ? renderFlavorDetail(detailFlavor, { isStaff: auth.isStaff }) : html`<p class="muted">Loading…</p>`);
      }
      return html`<div class="stack" data-card="${flavor.id}">${parts}</div>`;
    }

    function renderCatalog() {
      if (catalogState.status === 'ready') {
        return html`<div class="grid">${catalogState.flavors.map(f => renderCardSection(f))}</div>`;
      }
      return renderCatalogState(catalogState);
    }

    function renderAll() {
      const sections = [html`<h2>Flavors</h2>`];
      if (auth.isStaff) {
        sections.push(html`<button id="add-flavor-btn" class="btn primary" type="button">${showAddForm ? 'Cancel' : 'Add Flavor'}</button>`);
        if (showAddForm) sections.push(renderFlavorForm({ tagOptions: tags, values: {}, errors: addFormErrors }));
      }
      sections.push(renderFilterBar({ tags, ...filters }));
      sections.push(html`<div id="catalog">${renderCatalog()}</div>`);
      element.innerHTML = sections.join('');
      wire();
    }

    function wire() {
      element.querySelector('#search-input')?.addEventListener('change', onFilterChange);
      element.querySelector('#min-rating-select')?.addEventListener('change', onFilterChange);
      element.querySelector('#sort-select')?.addEventListener('change', onFilterChange);
      element.querySelectorAll('input[name="tags"]').forEach(el => {
        if (!el.closest('[data-card]')) el.addEventListener('change', onFilterChange);
      });
      element.querySelector('#retry-btn')?.addEventListener('click', loadFlavors);
      element.querySelector('#add-flavor-btn')?.addEventListener('click', () => {
        showAddForm = !showAddForm;
        addFormErrors = {};
        renderAll();
      });
      if (showAddForm) {
        element.querySelectorAll('#flavor-form').forEach(form => {
          if (!form.closest('[data-card]')) form.addEventListener('submit', onAddSubmit);
        });
      }
      element.querySelectorAll('[data-card]').forEach(card => {
        const id = card.dataset.card;
        card.querySelector('.card[data-id]')?.addEventListener('click', (event) => {
          if (event.target.closest('button')) return;
          onCardClick(id);
        });
        card.querySelector('.edit-btn')?.addEventListener('click', () => onEditClick(id));
        card.querySelector('.archive-btn')?.addEventListener('click', () => onArchiveClick(id));
        if (editingId === id) card.querySelector('#flavor-form')?.addEventListener('submit', (e) => onEditSubmit(e, id));
      });
    }

    function onFilterChange() {
      filters = collectFilterValues(element);
      loadFlavors();
    }

    async function onCardClick(id) {
      if (openId === id) {
        openId = null;
        detailFlavor = null;
        renderAll();
        return;
      }
      openId = id;
      editingId = null;
      detailFlavor = null;
      renderAll();
      try {
        detailFlavor = await ctx.api.get(`/api/flavors/${id}`);
      } catch {
        detailFlavor = null;
      }
      renderAll();
    }

    function onEditClick(id) {
      openId = null;
      editingId = editingId === id ? null : id;
      editErrors = {};
      renderAll();
    }

    async function onArchiveClick(id) {
      if (!window.confirm('Archive this flavor? It will no longer be visible to visitors.')) return;
      try {
        await ctx.api.del(`/api/flavors/${id}`);
        ctx.toast('Flavor archived.', 'success');
        ctx.events.emit('flavor:changed');
        await loadFlavors();
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    }

    async function onAddSubmit(event) {
      event.preventDefault();
      const values = collectFormValues(event.target);
      try {
        await ctx.api.post('/api/flavors', values);
        ctx.toast('Flavor added.', 'success');
        ctx.events.emit('flavor:changed');
        showAddForm = false;
        addFormErrors = {};
        await loadFlavors();
      } catch (err) {
        addFormErrors = classifyFlavorError(err.message);
        renderAll();
      }
    }

    async function onEditSubmit(event, id) {
      event.preventDefault();
      const values = collectFormValues(event.target);
      try {
        await ctx.api.patch(`/api/flavors/${id}`, values);
        ctx.toast('Flavor updated.', 'success');
        ctx.events.emit('flavor:changed');
        editingId = null;
        editErrors = {};
        await loadFlavors();
      } catch (err) {
        editErrors = classifyFlavorError(err.message);
        renderAll();
      }
    }

    tags = (await ctx.api.get('/api/tags')).tags;
    await refreshAuth();
    events.on('auth:changed', async () => {
      await refreshAuth();
      renderAll();
    });
    await loadFlavors();
  },
};

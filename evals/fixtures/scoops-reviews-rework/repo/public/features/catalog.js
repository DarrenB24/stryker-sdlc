// Public flavor catalog: search/filter/sort list plus a detail view with visible reviews.
import { html, formatDate } from '../lib/ui.js';

export function buildCatalogQuery({ q = '', tags = [], minRating = null, sort = 'name' } = {}) {
  const params = new URLSearchParams();
  if (q) params.set('q', q);
  if (tags.length > 0) params.set('tags', tags.join(','));
  if (minRating !== null) params.set('minRating', minRating);
  if (sort && sort !== 'name') params.set('sort', sort);
  const qs = params.toString();
  return qs ? '?' + qs : '';
}

export function renderFlavorCard(flavor) {
  const ratingText = flavor.averageRating === null
    ? 'No ratings yet'
    : `${flavor.averageRating} (${flavor.reviewCount} reviews)`;
  return html`
    <div class="card">
      <h3>${flavor.name}</h3>
      <p>${flavor.description}</p>
      <ul class="pill-list">${flavor.tags.map(tag => html`<li class="badge">${tag}</li>`)}</ul>
      <p class="muted">${ratingText}</p>
      <button class="btn primary" type="button" data-action="open-flavor" data-id="${flavor.id}">Open</button>
    </div>
  `;
}

export function renderEmptyState(message) {
  return html`<div class="card empty"><p>${message}</p></div>`;
}

export function renderReviewItem(review) {
  return html`
    <div class="card" data-id="${review.id}">
      <div class="row spread">
        <strong>${review.displayName}</strong>
        <span class="badge">${review.rating}</span>
      </div>
      <p>${review.text}</p>
      <p class="muted">${formatDate(review.createdAt)}</p>
    </div>
  `;
}

export default {
  id: 'catalog',
  title: 'Catalog',
  order: 10,
  async mount(element, ctx) {
    const { api, toast, html: h } = ctx;
    let tags = [];
    const filters = { q: '', tags: [], minRating: null, sort: 'name' };
    const listeners = [];
    const on = (el, type, fn) => { el.addEventListener(type, fn); listeners.push(() => el.removeEventListener(type, fn)); };

    try {
      ({ tags } = await api.get('/api/catalog/tags'));
    } catch (err) {
      toast(err.message, 'error');
    }

    element.innerHTML = h`
      <div class="stack">
        <div class="card">
          <div class="row">
            <div class="field">
              <label for="catalog-search">Search</label>
              <input id="catalog-search" type="text" placeholder="Search flavors...">
            </div>
            <div class="field">
              <label for="catalog-min-rating">Minimum rating</label>
              <select id="catalog-min-rating">
                <option value="">Any</option>
                <option value="1">1+</option>
                <option value="2">2+</option>
                <option value="3">3+</option>
                <option value="4">4+</option>
                <option value="5">5</option>
              </select>
            </div>
            <div class="field">
              <label for="catalog-sort">Sort by</label>
              <select id="catalog-sort">
                <option value="name">Name</option>
                <option value="rating">Rating</option>
                <option value="popularity">Popularity</option>
              </select>
            </div>
          </div>
          <div class="field">
            <label>Tags</label>
            <div class="row" id="catalog-tags">
              ${tags.map(tag => h`
                <label class="row">
                  <input type="checkbox" name="tag" value="${tag.name}">
                  ${tag.name}
                </label>
              `)}
            </div>
          </div>
        </div>
        <div id="catalog-results"></div>
      </div>
    `;

    const resultsEl = element.querySelector('#catalog-results');
    const searchInput = element.querySelector('#catalog-search');
    const minRatingSelect = element.querySelector('#catalog-min-rating');
    const sortSelect = element.querySelector('#catalog-sort');
    const tagCheckboxes = () => [...element.querySelectorAll('input[name="tag"]')];

    async function renderList() {
      try {
        const query = buildCatalogQuery(filters);
        const { flavors } = await api.get('/api/catalog/flavors' + query);
        resultsEl.innerHTML = flavors.length === 0
          ? renderEmptyState('No flavors match your filters yet.')
          : h`<div class="grid">${flavors.map(renderFlavorCard)}</div>`;
        for (const button of resultsEl.querySelectorAll('[data-action="open-flavor"]')) {
          on(button, 'click', () => openDetail(button.dataset.id));
        }
      } catch (err) {
        toast(err.message, 'error');
      }
    }

    async function openDetail(id) {
      try {
        const { flavor, reviews } = await api.get(`/api/catalog/flavors/${id}`);
        const ratingText = flavor.averageRating === null
          ? 'No ratings yet'
          : `${flavor.averageRating} (${flavor.reviewCount} reviews)`;
        resultsEl.innerHTML = h`
          <div class="card">
            <button class="btn" type="button" data-action="back-to-list">Back</button>
            <h2>${flavor.name}</h2>
            <p>${flavor.description}</p>
            <ul class="pill-list">${flavor.tags.map(tag => h`<li class="badge">${tag}</li>`)}</ul>
            <p class="muted">${ratingText}</p>
            <div class="stack">
              ${reviews.length === 0 ? renderEmptyState('No reviews yet.') : reviews.map(renderReviewItem)}
            </div>
          </div>
        `;
        on(resultsEl.querySelector('[data-action="back-to-list"]'), 'click', renderList);
      } catch (err) {
        toast(err.message, 'error');
      }
    }

    on(searchInput, 'input', () => { filters.q = searchInput.value; renderList(); });
    on(minRatingSelect, 'change', () => { filters.minRating = minRatingSelect.value === '' ? null : Number(minRatingSelect.value); renderList(); });
    on(sortSelect, 'change', () => { filters.sort = sortSelect.value; renderList(); });
    for (const checkbox of tagCheckboxes()) {
      on(checkbox, 'change', () => {
        filters.tags = tagCheckboxes().filter(c => c.checked).map(c => c.value);
        renderList();
      });
    }

    await renderList();

    return () => { for (const off of listeners) off(); };
  },
};

// Flavor catalog: browsing, search, filter and sort on the 'catalog' screen.
import { html, api, formData, events } from '../lib/ui.js';

const SELECTED_FLAVOR_KEY = 'scoops:selectedFlavorId';

export function renderAccountSummary(session) {
  if (session?.signedIn) {
    return html`<div class="card">
      <div class="section-head">
        <h2>Account</h2>
        <button type="button" class="btn ghost small" data-catalog-signout>Sign out</button>
      </div>
      <p>Signed in as ${session.email} ${session.isStaff ? html`<span class="badge accent">Staff</span>` : ''}</p>
    </div>`;
  }
  return html`<div class="card">
    <div class="section-head"><h2>Account</h2></div>
    <p>Not signed in. <a href="#/account">Sign in</a> or <a href="#/account">Sign up</a>.</p>
  </div>`;
}

export function renderFilters(values = {}) {
  const v = {
    name: values.name || '',
    tag: values.tag || '',
    minRating: values.minRating || '',
    sortBy: values.sortBy || '',
  };
  const ratingOption = n => html`<option value="${String(n)}" ${v.minRating === String(n) ? ' selected' : ''}>${String(n)}</option>`;
  return html`<div class="card">
    <div class="section-head"><h2>Filter</h2><p class="muted">Search, filter and sort the catalog.</p></div>
    <form data-filter-form class="row">
      <label class="field">Name<input type="text" name="name" value="${v.name}" placeholder="e.g. Vanilla"></label>
      <label class="field">Tag<input type="text" name="tag" value="${v.tag}" placeholder="e.g. nutty"></label>
      <label class="field">Minimum rating
        <select name="minRating">
          <option value="" ${v.minRating === '' ? ' selected' : ''}>Any</option>
          ${[1, 2, 3, 4, 5].map(ratingOption)}
        </select>
      </label>
      <label class="field">Sort by
        <select name="sortBy">
          <option value="" ${v.sortBy === '' ? ' selected' : ''}>Default</option>
          <option value="rating" ${v.sortBy === 'rating' ? ' selected' : ''}>Rating</option>
          <option value="popularity" ${v.sortBy === 'popularity' ? ' selected' : ''}>Popularity</option>
        </select>
      </label>
      <div class="field" style="justify-content:flex-end;flex-direction:row;gap:8px;">
        <button type="submit" class="btn primary small" data-apply>Apply</button>
        <button type="button" class="btn ghost small" data-clear>Clear</button>
      </div>
    </form>
  </div>`;
}

export function renderFlavorsTable({ loading, error, flavors, hasFilters } = {}) {
  if (loading) {
    return html`<div class="card"><p class="empty">Loading flavors…</p></div>`;
  }
  if (error) {
    return html`<div class="card"><p class="error">Could not load flavors — try again</p></div>`;
  }
  if (!flavors || flavors.length === 0) {
    const message = hasFilters
      ? 'No flavors match your filters — try Clear to see the full catalog'
      : 'No flavors yet — staff can add the first one above';
    return html`<div class="card"><p class="empty">${message}</p></div>`;
  }
  return html`<div class="card">
    <div class="section-head"><h2>Flavors</h2></div>
    <table class="table">
      <thead><tr><th>Name</th><th>Tags</th><th>Average rating</th><th>Reviews</th><th></th></tr></thead>
      <tbody>
        ${flavors.map(flavor => html`<tr>
          <td>${flavor.name}</td>
          <td>${(flavor.tags || []).map(tag => html`<span class="chip">${tag}</span>`)}</td>
          <td>${flavor.averageRating === null ? 'No ratings yet' : `${flavor.averageRating.toFixed(1)} ★`}</td>
          <td class="num">${String(flavor.reviewCount)}</td>
          <td><button type="button" class="btn ghost small" data-view="${flavor.id}">View</button></td>
        </tr>`)}
      </tbody>
    </table>
  </div>`;
}

export default {
  id: 'flavor-catalog',
  screen: 'catalog',
  title: 'Browse flavors',
  order: 10,
  async mount(element, ctx) {
    let session = { signedIn: false, email: null, isStaff: false };
    try {
      session = await ctx.api.get('/api/sessions/current');
    } catch {
      session = { signedIn: false, email: null, isStaff: false };
    }

    let filters = { name: '', tag: '', minRating: '', sortBy: '' };
    let state = { loading: true, error: null, flavors: null };

    const hasFilters = () => Boolean(filters.name || filters.tag || filters.minRating);

    function render() {
      element.innerHTML =
        renderAccountSummary(session) +
        renderFilters(filters) +
        renderFlavorsTable({ loading: state.loading, error: state.error, flavors: state.flavors, hasFilters: hasFilters() });
      wire();
    }

    function wire() {
      const form = element.querySelector('[data-filter-form]');
      if (form) {
        form.addEventListener('submit', e => {
          e.preventDefault();
          filters = formData(form);
          load();
        });
      }
      const clearButton = element.querySelector('[data-clear]');
      if (clearButton) {
        clearButton.addEventListener('click', () => {
          filters = { name: '', tag: '', minRating: '', sortBy: '' };
          load();
        });
      }
      const signoutButton = element.querySelector('[data-catalog-signout]');
      if (signoutButton) {
        signoutButton.addEventListener('click', async () => {
          await ctx.api.del('/api/sessions');
          session = { signedIn: false, email: null, isStaff: false };
          ctx.toast('Signed out', 'success');
          ctx.events.emit('session', { signedIn: false, email: null, isStaff: false });
          render();
        });
      }
      for (const button of element.querySelectorAll('[data-view]')) {
        button.addEventListener('click', () => {
          sessionStorage.setItem(SELECTED_FLAVOR_KEY, button.dataset.view);
          ctx.navigate('flavor-detail');
        });
      }
    }

    async function load() {
      state = { loading: true, error: null, flavors: null };
      render();
      const query = new URLSearchParams();
      if (filters.name) query.set('name', filters.name);
      if (filters.tag) query.set('tag', filters.tag);
      if (filters.minRating) query.set('minRating', filters.minRating);
      if (filters.sortBy) query.set('sortBy', filters.sortBy);
      const qs = query.toString();
      try {
        const result = await ctx.api.get('/api/flavors' + (qs ? `?${qs}` : ''));
        state = { loading: false, error: null, flavors: result.flavors };
      } catch (err) {
        state = { loading: false, error: err.message, flavors: null };
      }
      render();
    }

    const unsubscribe = ctx.events.on('session', detail => {
      session = detail;
      render();
    });

    await load();

    return unsubscribe;
  },
};

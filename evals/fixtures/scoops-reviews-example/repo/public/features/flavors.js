// Browse the flavor catalog, open a flavor to read its reviews and average rating, and (when signed in)
// leave a star rating and review. Pure render/format helpers are exported so node --test can check them.
import { html, formatDate } from '../lib/ui.js';

export function stars(rating) {
  const r = Math.round(Number(rating) || 0);
  return '★★★★★'.slice(0, r) + '☆☆☆☆☆'.slice(0, 5 - r);
}

export function flavorCard(flavor) {
  const avg = Number(flavor.average_rating) || 0;
  return html`<button class="card flavor-card" data-id="${flavor.id}">
    <div class="flavor-head"><h3>${flavor.name}</h3><span class="rating">${stars(avg)} <small>${avg.toFixed(2)}</small></span></div>
    <p class="muted">${flavor.description || 'No description yet.'}</p>
    <div class="tags">${(flavor.tags || []).map(t => html`<span class="tag">${t}</span>`)}</div>
  </button>`;
}

export function matches(flavor, query) {
  const q = (query || '').trim().toLowerCase();
  if (!q) return true;
  return [flavor.name, flavor.description, ...(flavor.tags || [])].join(' ').toLowerCase().includes(q);
}

export function sortFlavors(flavors, sort) {
  const list = [...flavors];
  if (sort === 'rating') list.sort((a, b) => (b.average_rating || 0) - (a.average_rating || 0));
  else if (sort === 'name') list.sort((a, b) => String(a.name).localeCompare(String(b.name)));
  return list;
}

export default {
  id: 'flavors',
  title: 'Flavors',
  order: 10,
  async mount(el, ctx) {
    const { api, toast, html, events } = ctx;
    let me = null;
    try { me = await api.get('/api/me'); } catch { me = null; }

    el.innerHTML = html`
      <div class="toolbar">
        <input id="q" type="search" placeholder="Search flavors or tags…" aria-label="Search flavors">
        <label>Min rating <select id="min"><option value="0">any</option><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option></select></label>
        <label>Sort <select id="sort"><option value="name">name</option><option value="rating">rating</option></select></label>
      </div>
      <div id="list" class="grid"><p class="muted">Loading flavors…</p></div>
      <div id="detail"></div>`;

    const list = el.querySelector('#list');
    const detail = el.querySelector('#detail');
    let all = [];

    async function load() {
      try { all = await api.get('/api/flavors'); } catch (e) { list.innerHTML = html`<p class="error">${e.message}</p>`; return; }
      render();
    }
    function render() {
      const q = el.querySelector('#q').value;
      const min = Number(el.querySelector('#min').value);
      const sort = el.querySelector('#sort').value;
      const rows = sortFlavors(all.filter(f => matches(f, q) && (f.average_rating || 0) >= min), sort);
      list.innerHTML = rows.length
        ? html`${rows.map(flavorCard)}`
        : html`<div class="card empty"><p class="muted">No flavors yet. ${me?.role === 'staff' ? 'Add one on the Staff tab.' : 'Check back soon!'}</p></div>`;
      for (const btn of list.querySelectorAll('.flavor-card')) btn.addEventListener('click', () => openFlavor(btn.dataset.id));
    }

    async function openFlavor(id) {
      detail.innerHTML = html`<p class="muted">Loading…</p>`;
      let flavor;
      try { flavor = await api.get('/api/flavors/' + id); } catch (e) { detail.innerHTML = html`<p class="error">${e.message}</p>`; return; }
      const reviews = flavor.reviews || [];
      const avg = Number(flavor.average_rating) || 0;
      const form = me ? html`
        <form id="reviewForm" class="card review-form">
          <h4>Write a review</h4>
          <label>Rating
            <select name="rating" required><option value="5">★★★★★</option><option value="4">★★★★</option><option value="3">★★★</option><option value="2">★★</option><option value="1">★</option></select>
          </label>
          <textarea name="text" rows="3" maxlength="2000" placeholder="What did you think? (optional)"></textarea>
          <button type="submit">Post review</button>
        </form>`
        : html`<p class="muted">Sign in on the Account tab to leave a review.</p>`;
      detail.innerHTML = html`
        <div class="card flavor-detail">
          <button class="link" id="back">← back to all flavors</button>
          <h2>${flavor.name}</h2>
          <p class="rating big">${stars(avg)} <small>${avg.toFixed(2)} · ${reviews.length} review${reviews.length === 1 ? '' : 's'}</small></p>
          <p>${flavor.description || ''}</p>
          <div class="tags">${(flavor.tags || []).map(t => html`<span class="tag">${t}</span>`)}</div>
          <h3>Reviews</h3>
          <div class="reviews">${reviews.length ? reviews.map(r => html`
            <div class="review ${r.hidden ? 'hidden-review' : ''}">
              <div class="review-head"><strong>${r.author_id}</strong><span>${stars(r.rating)}</span>${r.hidden ? html`<span class="tag warn">hidden</span>` : ''}</div>
              <p>${r.text || ''}</p>
            </div>`) : html`<p class="muted">No reviews yet — be the first!</p>`}</div>
          ${form}
        </div>`;
      detail.querySelector('#back').addEventListener('click', () => { detail.innerHTML = ''; });
      const rf = detail.querySelector('#reviewForm');
      if (rf) rf.addEventListener('submit', async e => {
        e.preventDefault();
        try {
          await api.post('/api/reviews', { flavor_id: id, rating: Number(rf.rating.value), text: rf.text.value });
          toast('Review posted!', 'success');
          await load();
          openFlavor(id);
        } catch (err) { toast(err.message, 'error'); }
      });
    }

    el.querySelector('#q').addEventListener('input', render);
    el.querySelector('#min').addEventListener('change', render);
    el.querySelector('#sort').addEventListener('change', render);
    const off1 = events.on('flavors:changed', load);
    const off2 = events.on('auth:changed', () => location.reload());
    await load();
    return () => { off1(); off2(); };
  },
};

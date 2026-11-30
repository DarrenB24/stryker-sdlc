// FR-006: flavor detail page - description, average rating, and visible reviews only.
import { html, formatDate } from '../lib/ui.js';

export function renderAccountSummary(session) {
  if (session?.signedIn) {
    return html`
      <div class="card">
        <div class="split">
          <div>Signed in as ${session.email}</div>
          ${session.isStaff ? html`<span class="badge">Staff</span>` : ''}
        </div>
        <button type="button" class="btn ghost" data-signout>Sign out</button>
      </div>
    `;
  }
  return html`
    <div class="card">
      <div>Not signed in</div>
      <a href="#">Sign up</a>
      <a href="#">Sign in</a>
    </div>
  `;
}

export function renderFlavorDetail(flavor, averageRating, reviewCount) {
  const ratingLine = averageRating === null
    ? 'No ratings yet'
    : `${averageRating.toFixed(1)} ★ from ${reviewCount} reviews`;
  return html`
    <div class="card">
      <div class="section-head">
        <h2>${flavor.name}</h2>
      </div>
      <p>${flavor.description}</p>
      <div class="row">
        ${(flavor.tags ?? []).map(tag => html`<span class="chip">${tag}</span>`)}
      </div>
      <div>${ratingLine}</div>
      <button type="button" class="btn ghost" data-back-to-catalog>Back to catalog</button>
    </div>
  `;
}

export function renderReviewList(reviews) {
  if (!reviews.length) {
    return html`
      <div class="card">
        <div class="section-head"><h2>Reviews</h2></div>
        <div class="empty">No reviews yet — be the first to share one</div>
      </div>
    `;
  }
  return html`
    <div class="card">
      <div class="section-head"><h2>Reviews</h2></div>
      <ul class="list">
        ${reviews.map(review => html`
          <li data-review-id="${review.id}">
            <div class="stack">
              <div class="row spread">
                <strong>${review.authorEmail}</strong>
                <span class="badge accent">${review.rating} ★</span>
              </div>
              <p>${review.text}</p>
              <span class="muted small">${formatDate(review.createdAt)}</span>
            </div>
            <div data-review-actions="${review.id}"></div>
          </li>
        `)}
      </ul>
    </div>
  `;
}

async function loadFlavor(ctx, flavorId, element) {
  let session;
  try {
    session = await ctx.api.get('/api/sessions/current');
  } catch {
    session = { signedIn: false, email: null, isStaff: false };
  }

  if (!flavorId) {
    element.innerHTML = renderAccountSummary(session) + html`
      <div class="card error">This flavor could not be found — it may have been removed</div>
    `;
    wire(element, ctx);
    return;
  }

  let data;
  try {
    data = await ctx.api.get(`/api/flavors/${encodeURIComponent(flavorId)}`);
  } catch {
    element.innerHTML = renderAccountSummary(session) + html`
      <div class="card error">This flavor could not be found — it may have been removed</div>
    `;
    wire(element, ctx);
    return;
  }

  element.innerHTML = renderAccountSummary(session)
    + renderFlavorDetail(data.flavor, data.averageRating, data.reviews.length)
    + renderReviewList(data.reviews);
  wire(element, ctx);
}

function wire(element, ctx) {
  const signoutButton = element.querySelector('[data-signout]');
  if (signoutButton) {
    signoutButton.addEventListener('click', async () => {
      await ctx.api.del('/api/sessions');
      ctx.toast('Signed out', 'success');
      ctx.events.emit('session', { signedIn: false, email: null, isStaff: false });
      ctx.navigate('catalog');
    });
  }

  const backButton = element.querySelector('[data-back-to-catalog]');
  if (backButton) {
    backButton.addEventListener('click', () => ctx.navigate('catalog'));
  }
}

export default {
  id: 'flavor-detail',
  screen: 'flavor-detail',
  title: 'Flavor Detail',
  order: 10,
  async mount(element, ctx) {
    element.innerHTML = html`<div class="card">Loading flavor details…</div>`;
    const flavorId = typeof sessionStorage !== 'undefined' ? sessionStorage.getItem('scoops:flavorId') : null;
    const refresh = () => loadFlavor(ctx, flavorId, element);
    await refresh();
    const off = ctx.events.on('review-changed', refresh);
    return off;
  },
};

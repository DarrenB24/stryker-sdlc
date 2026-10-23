// Moderation tab: staff can hide, unhide, or permanently remove reviews.
import { html } from '../lib/ui.js';

export function renderGate({ signedIn, isStaff }) {
  if (!signedIn || !isStaff) {
    return html`
      <div class="card">
        <p>Only staff can manage moderation.</p>
      </div>
    `;
  }
  return renderFlavorPicker({ results: [] });
}

export function renderFlavorPicker({ q = '', results = [] }) {
  return html`
    <div class="card stack">
      <form id="flavor-search-form">
        <label class="field">
          <span>Find a flavor</span>
          <input id="flavor-search-input" name="q" type="text" value="${q}" placeholder="Search flavors...">
        </label>
      </form>
      ${results.length === 0 && q.trim() !== ''
        ? html`<p>No flavors match your search.</p>`
        : html`<ul class="stack">${results.map(result => html`
            <li data-flavor-id="${result.id}" class="row">${result.name}</li>
          `)}</ul>`}
    </div>
  `;
}

export function renderReviewModerationItem(review) {
  const actions = [];
  if (review.status === 'visible') {
    actions.push(html`<button data-action="hide" data-review-id="${review.id}" class="btn" type="button">Hide</button>`);
    actions.push(html`<button data-action="remove" data-review-id="${review.id}" class="btn" type="button">Remove</button>`);
  } else if (review.status === 'hidden') {
    actions.push(html`<button data-action="unhide" data-review-id="${review.id}" class="btn" type="button">Unhide</button>`);
    actions.push(html`<button data-action="remove" data-review-id="${review.id}" class="btn" type="button">Remove</button>`);
  }
  return html`
    <li class="card stack" data-review-id="${review.id}">
      <div class="row">
        <strong>${review.authorDisplayName}</strong>
        <span>${review.rating} ★</span>
        <span class="badge">${review.status}</span>
      </div>
      <p>${review.text}</p>
      <div class="row">${actions}</div>
    </li>
  `;
}

export function renderModerationPanel({ flavor }) {
  if (!flavor) return renderFlavorPicker({ results: [] });
  return html`
    <div class="card stack">
      <h3>${flavor.name}</h3>
      <ul class="stack">${flavor.reviews.map(renderReviewModerationItem)}</ul>
    </div>
  `;
}

function renderConfirmDialog({ action, reviewId, permanent }) {
  return html`
    <div class="card stack" data-confirm-for="${reviewId}">
      ${permanent ? html`<p><strong>This action is permanent.</strong></p>` : ''}
      ${action !== 'unhide' ? html`
        <label class="field">
          <span>Reason (optional)</span>
          <textarea data-role="reason" maxlength="500"></textarea>
        </label>
      ` : ''}
      <div class="row">
        <button data-action="confirm" data-confirm-action="${action}" data-review-id="${reviewId}" class="btn primary" type="button">Confirm</button>
        <button data-action="cancel-confirm" class="btn" type="button">Cancel</button>
      </div>
    </div>
  `;
}

export default {
  id: 'moderation',
  title: 'Moderation',
  order: 30,
  async mount(element, ctx) {
    const me = await ctx.api.get('/api/auth/me');
    if (!me.signedIn || !me.isStaff) {
      element.innerHTML = renderGate({ signedIn: me.signedIn, isStaff: me.isStaff });
      return;
    }

    let searchQuery = '';
    let searchResults = [];
    let flavor = null;
    let openConfirm = null; // { action, reviewId }

    const render = () => {
      if (!flavor) {
        element.innerHTML = renderFlavorPicker({ q: searchQuery, results: searchResults });
        attachPickerHandlers();
        return;
      }
      const panel = renderModerationPanel({ flavor });
      const confirmHtml = openConfirm
        ? renderConfirmDialog({ action: openConfirm.action, reviewId: openConfirm.reviewId, permanent: openConfirm.action === 'remove' })
        : '';
      element.innerHTML = html`
        <div class="stack">
          <button data-action="back-to-search" class="btn" type="button">Back to search</button>
          ${panel}
          ${confirmHtml}
        </div>
      `;
      attachPanelHandlers();
    };

    function attachPickerHandlers() {
      const form = element.querySelector('#flavor-search-form');
      const input = element.querySelector('#flavor-search-input');
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        await runSearch();
      });
      input.addEventListener('input', async () => {
        await runSearch();
      });
      element.querySelectorAll('[data-flavor-id]').forEach(el => {
        el.addEventListener('click', async () => {
          await loadFlavor(el.getAttribute('data-flavor-id'));
        });
      });
    }

    async function runSearch() {
      const input = element.querySelector('#flavor-search-input');
      searchQuery = input.value;
      searchResults = await ctx.api.get(`/api/flavors?q=${encodeURIComponent(searchQuery)}`);
      render();
    }

    async function loadFlavor(id) {
      flavor = await ctx.api.get(`/api/flavors/${id}`);
      openConfirm = null;
      render();
    }

    function attachPanelHandlers() {
      const backBtn = element.querySelector('[data-action="back-to-search"]');
      backBtn.addEventListener('click', () => {
        flavor = null;
        openConfirm = null;
        render();
      });

      element.querySelectorAll('[data-action="hide"], [data-action="unhide"], [data-action="remove"]').forEach(el => {
        el.addEventListener('click', () => {
          openConfirm = { action: el.getAttribute('data-action'), reviewId: el.getAttribute('data-review-id') };
          render();
        });
      });

      const cancelBtn = element.querySelector('[data-action="cancel-confirm"]');
      if (cancelBtn) {
        cancelBtn.addEventListener('click', () => {
          openConfirm = null;
          render();
        });
      }

      const confirmBtn = element.querySelector('[data-action="confirm"]');
      if (confirmBtn) {
        confirmBtn.addEventListener('click', async () => {
          const action = confirmBtn.getAttribute('data-confirm-action');
          const reviewId = confirmBtn.getAttribute('data-review-id');
          const reasonField = element.querySelector('[data-role="reason"]');
          const reason = reasonField ? reasonField.value : undefined;
          const body = action === 'unhide' ? {} : { reason };
          try {
            await ctx.api.post(`/api/reviews/${reviewId}/${action}`, body);
            const messages = { hide: 'Review hidden.', unhide: 'Review unhidden.', remove: 'Review removed.' };
            ctx.toast(messages[action], 'success');
            ctx.events.emit('review:changed');
            openConfirm = null;
            flavor = await ctx.api.get(`/api/flavors/${flavor.id}`);
            render();
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      }
    }

    render();
  },
};

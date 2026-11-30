// Staff-only [Delete] action on the Flavors table rows, cascading a flavor's reviews (UR-007).
import { html } from '../lib/ui.js';

// FR-012: warns how many reviews will also be deleted, or a plain confirmation when there are none.
export function confirmMessage(reviewCount) {
  const count = Number(reviewCount);
  if (count > 0) return `Delete this flavor? Its ${count} reviews will also be permanently deleted.`;
  return 'Delete this flavor?';
}

export function renderDeleteButton(flavor) {
  return html`<button type="button" class="btn danger small" data-delete-flavor="${flavor.id}">Delete</button>`;
}

export function renderErrorBanner(message) {
  return html`<div class="error">${message}</div>`;
}

function wireRow(row, ctx) {
  const actions = row.querySelector('[data-row-actions]');
  if (!actions || actions.querySelector('[data-delete-flavor]')) return;
  const id = row.getAttribute('data-flavor-id');
  const reviewCount = row.getAttribute('data-review-count');
  actions.insertAdjacentHTML('beforeend', renderDeleteButton({ id, reviewCount }));
  const button = actions.querySelector('[data-delete-flavor]');
  button.addEventListener('click', async () => {
    if (!window.confirm(confirmMessage(reviewCount))) return;
    try {
      await ctx.api.del('/api/flavors/' + id);
      ctx.toast('Flavor removed', 'success');
      ctx.events.emit('flavors');
    } catch {
      ctx.element.innerHTML = renderErrorBanner('Could not delete flavor — try again');
    }
  });
}

export default {
  id: 'flavor-removal',
  screen: 'catalog',
  title: 'Remove flavor',
  order: 40,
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
    const scoped = { ...ctx, element };
    const scan = () => {
      for (const row of document.querySelectorAll('[data-flavor-row]')) wireRow(row, scoped);
    };
    scan();
    return ctx.events.on('flavors', scan);
  },
};

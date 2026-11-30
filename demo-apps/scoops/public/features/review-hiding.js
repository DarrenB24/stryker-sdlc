// Staff-only [Hide] action on review rows elsewhere on the 'flavor-detail' screen; this module
// renders no section of its own (see mount), it augments other regions' rows via [data-review-id].
import { html } from '../lib/ui.js';

// FR-019: the confirm prompt's exact wording
export const CONFIRM_MESSAGE = 'Hide this review? It cannot later be un-hidden.';

// FR-017: only a signed-in staff account may hide a review
export function canHideReview(session) {
  return Boolean(session && session.isStaff);
}

export function renderHideAction(review) {
  return html`<button type="button" class="btn ghost" data-hide-review="${review.id}">Hide</button>`;
}

export default {
  id: 'review-hiding',
  screen: 'flavor-detail',
  title: 'Hide review',
  order: 46,
  async mount(element, ctx) {
    let session;
    try {
      session = await ctx.api.get('/api/sessions/current');
    } catch {
      session = { signedIn: false, email: null, isStaff: false };
    }
    // Leaves element empty: the kit's .feature:empty rule hides this module's own section, since
    // its job is to augment another region's rows, not render a card of its own.
    element.innerHTML = '';

    const wire = (row) => {
      row.setAttribute('data-hide-wired', 'true');
      const id = row.getAttribute('data-review-id');
      row.insertAdjacentHTML('beforeend', renderHideAction({ id }));
      const button = row.querySelector(`[data-hide-review="${CSS.escape(id)}"]`);
      button.addEventListener('click', async () => {
        if (!window.confirm(CONFIRM_MESSAGE)) return;
        try {
          await ctx.api.post(`/api/reviews/${id}/hide`, {});
          ctx.toast('Review hidden', 'success');
          ctx.events.emit('reviews:changed');
        } catch (err) {
          ctx.toast(err.message, 'error');
        }
      });
    };

    const scan = () => {
      for (const row of document.querySelectorAll('[data-review-id]')) {
        if (row.getAttribute('data-hide-wired')) continue;
        if (!canHideReview(session)) continue;
        wire(row);
      }
    };

    scan();
    const observer = new MutationObserver(scan);
    observer.observe(document.body, { childList: true, subtree: true });
    const off = ctx.events.on('session', (s) => { session = s; scan(); });

    return () => {
      observer.disconnect();
      off();
    };
  },
};

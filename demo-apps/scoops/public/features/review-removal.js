// Wires the delete action for a member's own review (TASK-008's 'delete-review' event) and staff's
// [Delete] action on any review row (data-delete-review buttons rendered in the reviews list).
import { html } from '../lib/ui.js';

// FR-019: confirmation prompt text shared by both delete paths.
export const CONFIRM_MESSAGE = 'Delete this review? This cannot be undone.';

// FR-018: staff-only delete action, available on any review row (visible or hidden, own or another's).
export function renderStaffDeleteButton(review, session) {
  if (!session?.isStaff || !review?.id) return '';
  return html`<button type="button" class="btn danger" data-delete-review="${review.id}">Delete</button>`;
}

export default {
  id: 'review-removal',
  screen: 'flavor-detail',
  title: 'Review removal',
  order: 45,
  async mount(element, ctx) {
    element.innerHTML = '';

    const deleteReview = async (id) => {
      if (!window.confirm(CONFIRM_MESSAGE)) return;
      try {
        await ctx.api.del('/api/reviews/' + id);
        ctx.toast('Review deleted', 'success');
        ctx.events.emit('reviews-changed');
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    };

    const offDeleteReview = ctx.events.on('delete-review', (detail) => {
      const id = typeof detail === 'string' ? detail : detail?.id;
      if (id) deleteReview(id);
    });

    const clickHandler = (event) => {
      const button = event.target.closest?.('[data-delete-review]');
      if (!button) return;
      const id = button.dataset.deleteReview;
      if (id) deleteReview(id);
    };
    document.addEventListener('click', clickHandler);

    return () => {
      offDeleteReview();
      document.removeEventListener('click', clickHandler);
    };
  },
};

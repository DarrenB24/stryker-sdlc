import { html, formData } from '../lib/ui.js';

// FR-016: find the signed-in member's own review in a flavor's review list
export function findOwnReview(session, reviews) {
  if (session?.signedIn !== true) return undefined;
  const list = Array.isArray(reviews) ? reviews : [];
  return list.find(r => String(r?.authorEmail ?? '').toLowerCase() === String(session.email ?? '').toLowerCase());
}

export function renderEditForm(review, fieldErrors = {}) {
  const ratingOptions = [1, 2, 3, 4, 5].map(value => html`
    <label class="chip">
      <input type="radio" name="rating" value="${value}" ${value === Number(review.rating) ? 'checked' : ''} />
      ${value}
    </label>
  `);
  return html`
    <form data-review-edit-form><div class="stack">
      <div class="field">
        <label>Rating</label>
        <div class="row">${ratingOptions}</div>
        ${fieldErrors.rating ? html`<div class="field-error">${fieldErrors.rating}</div>` : ''}
      </div>
      <div class="field">
        <label>Review text</label>
        <textarea name="text">${review.text ?? ''}</textarea>
        ${fieldErrors.text ? html`<div class="field-error">${fieldErrors.text}</div>` : ''}
      </div>
      <div class="row">
        <button type="submit" class="btn primary">Save changes</button>
        <button type="button" data-delete-review class="btn danger">Delete review</button>
      </div>
    </div></form>
  `;
}

export function classifyEditError(message) {
  return /rating/i.test(message) ? { field: 'rating', message } : { field: 'text', message };
}

export default {
  id: 'review-editing',
  screen: 'flavor-detail',
  title: 'Edit your review',
  order: 21,
  async mount(element, ctx) {
    const flavorId = sessionStorage.getItem('scoops:flavorId');

    async function load(targetFlavorId) {
      let session;
      try {
        session = await ctx.api.get('/api/sessions/current');
      } catch {
        session = { signedIn: false, email: null, isStaff: false };
      }

      let data;
      try {
        data = await ctx.api.get('/api/flavors/' + targetFlavorId);
      } catch {
        data = { reviews: [] };
      }

      const reviews = Array.isArray(data?.reviews) ? data.reviews : [];
      const review = findOwnReview(session, reviews);

      if (!review) {
        element.innerHTML = '';
        return;
      }

      render(review, targetFlavorId);
    }

    function render(review, targetFlavorId, fieldErrors = {}) {
      element.innerHTML = renderEditForm(review, fieldErrors);
      wire(review, targetFlavorId);
    }

    function wire(review, targetFlavorId) {
      const form = element.querySelector('[data-review-edit-form]');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const data = formData(form);
        const body = { rating: Number(data.rating), text: data.text === '' ? null : data.text };
        try {
          const result = await ctx.api.put('/api/reviews/' + review.id, body);
          ctx.toast('Review updated', 'success');
          ctx.events.emit('reviews-changed', targetFlavorId);
          render(result.review, targetFlavorId);
        } catch (err) {
          const { field, message } = classifyEditError(err.message);
          render(review, targetFlavorId, { [field]: message });
        }
      });

      const deleteButton = element.querySelector('[data-delete-review]');
      deleteButton.addEventListener('click', () => {
        ctx.events.emit('delete-review', { reviewId: review.id, flavorId: targetFlavorId });
      });
    }

    if (!flavorId) {
      element.innerHTML = '';
    } else {
      await load(flavorId);
    }

    // FR-016: switch into the Edit your review form when TASK-007's create attempt is rejected as a duplicate
    ctx.events.on('review-exists', eventFlavorId => {
      if (eventFlavorId === sessionStorage.getItem('scoops:flavorId')) load(eventFlavorId);
    });
  },
};

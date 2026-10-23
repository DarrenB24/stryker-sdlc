// My Reviews tab: write, edit and delete the signed-in member's own reviews.
import { html, formData } from '../lib/ui.js';

export function validateReview({ flavorId, rating, text } = {}, { requireFlavor = true } = {}) {
  const errors = {};
  if (requireFlavor && !flavorId) errors.flavorId = 'Please choose a flavor';
  const numRating = Number(rating);
  if (!Number.isInteger(numRating) || numRating < 1 || numRating > 5) errors.rating = 'Rating must be an integer between 1 and 5';
  if (text !== undefined && text !== null && String(text).length > 2000) errors.text = 'Review must be 2000 characters or fewer';
  return errors;
}

function errorLine(message) {
  return message ? html`<p class="error">${message}</p>` : '';
}

export function renderReviewForm({ flavors = [], errors = {}, draft = {} } = {}) {
  return html`
    <form id="review-form" class="card stack">
      <h3>Write a Review</h3>
      ${errorLine(errors.form)}
      <div class="field">
        <label>Flavor</label>
        <select name="flavorId">
          <option value="">Select a flavor</option>
          ${flavors.map(flavor => html`<option value="${flavor.id}">${flavor.name}</option>`)}
        </select>
        ${errorLine(errors.flavorId)}
      </div>
      <div class="field">
        <label>Rating</label>
        <input type="number" name="rating" min="1" max="5" value="${draft.rating ?? ''}" />
        ${errorLine(errors.rating)}
      </div>
      <div class="field">
        <label>Review (optional)</label>
        <textarea name="text" data-max="2000" maxlength="2000">${draft.text ?? ''}</textarea>
        ${errorLine(errors.text)}
      </div>
      <button type="submit" class="btn primary">Submit Review</button>
    </form>
  `;
}

export function renderReviewItem(review) {
  const actions = review.status === 'visible'
    ? html`
        <button data-action="edit-review" data-id="${review.id}" class="btn">Edit</button>
        <button data-action="delete-review" data-id="${review.id}" class="btn">Delete</button>
      `
    : '';
  return html`
    <div class="row" data-id="${review.id}">
      <div class="stack">
        <strong>${review.flavorName}</strong>
        <span>Rating: ${review.rating}</span>
        ${review.text ? html`<p>${review.text}</p>` : ''}
        <span class="badge">${review.status}</span>
      </div>
      <div class="stack">
        ${actions}
      </div>
    </div>
  `;
}

export function renderEditForm(review) {
  return html`
    <form id="edit-review-form-${review.id}" class="stack" data-id="${review.id}">
      <div class="field">
        <label>Rating</label>
        <input type="number" name="rating" min="1" max="5" value="${review.rating}" />
      </div>
      <div class="field">
        <label>Review</label>
        <textarea name="text" data-max="2000" maxlength="2000">${review.text ?? ''}</textarea>
      </div>
      <button type="submit" class="btn primary">Save</button>
      <button type="button" data-action="cancel-edit" data-id="${review.id}" class="btn">Cancel</button>
    </form>
  `;
}

export default {
  id: 'reviews',
  title: 'My Reviews',
  order: 20,
  async mount(element, ctx) {
    let state = { member: null, flavors: [], reviews: [], formErrors: {}, editingId: null };
    let authUnsubscribe = null;

    const render = () => {
      if (!state.member) {
        element.innerHTML = html`<div class="card"><p>Please sign in to write a review.</p></div>`;
        return;
      }
      element.innerHTML = html`
        <div class="stack">
          ${renderReviewForm({ flavors: state.flavors, errors: state.formErrors })}
          <div class="stack">
            ${state.reviews.map(review => (
              review.id === state.editingId ? renderEditForm(review) : renderReviewItem(review)
            ))}
          </div>
        </div>
      `;
      wire();
    };

    const refreshReviews = async () => {
      const { reviews } = await ctx.api.get('/api/reviews/mine');
      state = { ...state, reviews };
    };

    const wire = () => {
      const reviewForm = element.querySelector('#review-form');
      reviewForm?.addEventListener('submit', async e => {
        e.preventDefault();
        const body = formData(reviewForm);
        const errors = validateReview(body);
        if (Object.keys(errors).length) {
          state = { ...state, formErrors: errors };
          render();
          return;
        }
        try {
          await ctx.api.post('/api/reviews', body);
          await refreshReviews();
          state = { ...state, formErrors: {} };
          render();
          ctx.toast('Review submitted', 'success');
          ctx.events.emit('reviews:changed');
        } catch (err) {
          state = { ...state, formErrors: { form: err.message } };
          render();
          ctx.toast(err.message, 'error');
        }
      });

      element.querySelectorAll('[data-action="edit-review"]').forEach(button => {
        button.addEventListener('click', () => {
          state = { ...state, editingId: button.dataset.id };
          render();
        });
      });

      element.querySelectorAll('[data-action="cancel-edit"]').forEach(button => {
        button.addEventListener('click', () => {
          state = { ...state, editingId: null };
          render();
        });
      });

      element.querySelectorAll('[data-action="delete-review"]').forEach(button => {
        button.addEventListener('click', async () => {
          try {
            await ctx.api.del(`/api/reviews/${button.dataset.id}`);
            await refreshReviews();
            render();
            ctx.toast('Review deleted', 'success');
            ctx.events.emit('reviews:changed');
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });

      element.querySelectorAll('form[id^="edit-review-form-"]').forEach(form => {
        form.addEventListener('submit', async e => {
          e.preventDefault();
          const id = form.dataset.id;
          const body = formData(form);
          const errors = validateReview(body, { requireFlavor: false });
          if (Object.keys(errors).length) {
            ctx.toast(Object.values(errors)[0], 'error');
            return;
          }
          try {
            await ctx.api.put(`/api/reviews/${id}`, { rating: body.rating, text: body.text });
            await refreshReviews();
            state = { ...state, editingId: null };
            render();
            ctx.toast('Review updated', 'success');
            ctx.events.emit('reviews:changed');
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });
    };

    const loadSignedIn = async () => {
      const [{ flavors }, { reviews }] = await Promise.all([
        ctx.api.get('/api/catalog/flavors'),
        ctx.api.get('/api/reviews/mine'),
      ]);
      state = { ...state, flavors, reviews, formErrors: {}, editingId: null };
      render();
    };

    const onAuthChanged = async ({ member }) => {
      state = { ...state, member };
      if (member) await loadSignedIn();
      else render();
    };

    const { member } = await ctx.api.get('/api/auth/me');
    state = { ...state, member };
    if (member) await loadSignedIn();
    else render();

    authUnsubscribe = ctx.events.on('auth:changed', onAuthChanged);

    return () => {
      authUnsubscribe?.();
    };
  },
};

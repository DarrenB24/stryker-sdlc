// Member writes a review on the flavor-detail screen.
import { html, formData } from '../lib/ui.js';

// Must equal routes/review-authoring.js's DUPLICATE_REVIEW_MESSAGE byte-for-byte.
export const DUPLICATE_REVIEW_MESSAGE = 'You have already reviewed this flavor — edit your review below instead';

// FR-013: a 1-5 star rating widget plus optional review text.
export function renderWriteForm(fieldErrors = {}) {
  const stars = [1, 2, 3, 4, 5].map(n => html`
    <label class="chip">
      <input type="radio" name="rating" value="${n}" required />${n}
    </label>
  `);
  return html`
    <div class="card">
      <div class="section-head">
        <div>
          <h2>Write a review</h2>
          <p>Share a rating and, if you like, a few words.</p>
        </div>
      </div>
      <form data-review-form>
        <div class="stack">
          <div class="field">
            <label>Rating</label>
            <div class="row">${stars}</div>
            ${fieldErrors.rating ? html`<div class="field-error">${fieldErrors.rating}</div>` : ''}
          </div>
          <div class="field">
            <label>Review text</label>
            <textarea name="text" maxlength="2000" placeholder="Optional"></textarea>
            ${fieldErrors.text ? html`<div class="field-error">${fieldErrors.text}</div>` : ''}
          </div>
          <div class="row">
            <button type="submit" class="btn primary">Submit review</button>
          </div>
        </div>
      </form>
    </div>
  `;
}

// FR-013: show the form only when signed in and the member has no existing review on this flavor.
export function shouldShowForm(session, reviews) {
  if (!session?.signedIn) return false;
  const list = Array.isArray(reviews) ? reviews : [];
  const email = String(session.email || '').toLowerCase();
  return !list.some(review => String(review?.email || '').toLowerCase() === email);
}

// Sorts a 400 error message into the duplicate hand-off case or a field-level error.
export function classifyReviewError(message) {
  if (message === DUPLICATE_REVIEW_MESSAGE) return { type: 'duplicate' };
  if (/rating/i.test(message)) return { type: 'field', field: 'rating', message };
  return { type: 'field', field: 'text', message };
}

export default {
  id: 'review-authoring',
  screen: 'flavor-detail',
  title: 'Write a review',
  order: 20,
  async mount(element, ctx) {
    const flavorId = sessionStorage.getItem('scoops:flavorId');
    if (!flavorId) {
      element.innerHTML = '';
      return;
    }

    let session;
    try {
      session = await ctx.api.get('/api/sessions/current');
    } catch {
      session = { signedIn: false, email: null };
    }

    let reviews = [];
    try {
      const data = await ctx.api.get('/api/flavors/' + flavorId);
      reviews = Array.isArray(data?.reviews) ? data.reviews : [];
    } catch {
      reviews = [];
    }

    if (!shouldShowForm(session, reviews)) {
      element.innerHTML = '';
      return;
    }

    const attach = () => {
      const form = element.querySelector('[data-review-form]');
      if (!form) return;
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const fields = formData(form);
        try {
          await ctx.api.post('/api/reviews', { flavorId, rating: Number(fields.rating), text: fields.text || undefined });
          ctx.toast('Review submitted', 'success');
          ctx.events.emit('reviews-changed', flavorId);
          element.innerHTML = '';
        } catch (err) {
          const classified = classifyReviewError(err.message);
          if (classified.type === 'duplicate') {
            ctx.events.emit('review-exists', flavorId);
            element.innerHTML = '';
          } else {
            element.innerHTML = renderWriteForm({ [classified.field]: classified.message });
            attach();
          }
        }
      });
    };

    element.innerHTML = renderWriteForm();
    attach();
  },
};

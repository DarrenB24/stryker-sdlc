// My Reviews tab: submit, edit and delete a member's own review on a flavor.
import { html, formData } from '../lib/ui.js';

export function formatCharCount(text) {
  return `${2000 - String(text || '').length} characters remaining`;
}

export function renderFlavorPicker({ q = '', results = [] }) {
  return html`
    <div class="card stack">
      <form id="flavor-search-form" class="row">
        <label class="field">
          <span>Find a flavor</span>
          <input id="flavor-search-input" name="q" type="text" value="${q}" placeholder="Search flavors...">
        </label>
      </form>
      ${results.length === 0 && q.trim() !== ''
        ? html`<p>No flavors match your search.</p>`
        : html`<ul class="stack">${results.map(result => html`
            <li data-flavor-id="${result.id}" class="row"><button type="button" data-action="pick-flavor" data-flavor-id="${result.id}">${result.name}</button></li>
          `)}</ul>`}
    </div>
  `;
}

export function renderSubmitForm({ errors = {} } = {}) {
  return html`
    <form id="review-form" class="card stack">
      <h3>Submit Review</h3>
      ${errors.rating ? html`<p class="badge error">${errors.rating}</p>` : ''}
      <div class="row" id="rating-input">
        ${[1, 2, 3, 4, 5].map(n => html`
          <label><input type="radio" name="rating" value="${n}" required> ${n}</label>
        `)}
      </div>
      ${errors.text ? html`<p class="badge error">${errors.text}</p>` : ''}
      <label class="field">
        <span>Review (optional)</span>
        <textarea name="text" maxlength="2000"></textarea>
      </label>
      <p id="char-count">${formatCharCount('')}</p>
      <button class="btn primary" type="submit">Submit Review</button>
    </form>
  `;
}

export function renderEditForm({ rating, text }, { errors = {} } = {}) {
  return html`
    <form id="edit-review-form" class="card stack">
      <h3>Edit Review</h3>
      ${errors.rating ? html`<p class="badge error">${errors.rating}</p>` : ''}
      <div class="row" id="rating-input">
        ${[1, 2, 3, 4, 5].map(n => html`
          <label><input type="radio" name="rating" value="${n}" ${n === rating ? 'checked' : ''}> ${n}</label>
        `)}
      </div>
      ${errors.text ? html`<p class="badge error">${errors.text}</p>` : ''}
      <label class="field">
        <span>Review (optional)</span>
        <textarea name="text" maxlength="2000">${text}</textarea>
      </label>
      <p id="char-count">${formatCharCount(text)}</p>
      <button class="btn primary" type="submit">Save</button>
      <button type="button" data-action="cancel">Cancel</button>
    </form>
  `;
}

export function renderReviewItem(review) {
  return html`
    <li class="card stack" data-review-id="${review.id}">
      <p><strong>${review.authorDisplayName}</strong> — ${review.rating} ★</p>
      <p>${review.text}</p>
      ${review.canEdit === true ? html`
        <div class="row">
          <button type="button" data-action="edit" data-review-id="${review.id}">Edit</button>
          <button type="button" data-action="delete" data-review-id="${review.id}">Delete</button>
        </div>
      ` : ''}
    </li>
  `;
}

export function renderMyReviewsPanel({ isSignedIn, flavor, ownReview }) {
  if (!flavor) {
    return renderFlavorPicker({ results: [] });
  }

  const hasEditableOwnReview = (flavor.reviews || []).some(r => r.canEdit === true);
  const ownStatus = ownReview && ownReview.review ? ownReview.review.status : null;

  let actionSection = '';
  if (!isSignedIn) {
    actionSection = html`<p>You must be signed in to leave a review.</p>`;
  } else if (ownStatus === 'hidden') {
    actionSection = html`<p>Your review is locked while it's under review by staff.</p>`;
  } else if (!hasEditableOwnReview && (ownReview === null || ownReview.review === null)) {
    actionSection = renderSubmitForm({});
  }

  return html`
    <div class="card stack">
      <h2>${flavor.name}</h2>
      <p>${flavor.description}</p>
      <ul class="stack">${(flavor.reviews || []).map(r => renderReviewItem(r))}</ul>
      ${actionSection}
    </div>
  `;
}

export default {
  id: 'reviews',
  title: 'My Reviews',
  order: 20,
  async mount(element, ctx) {
    let q = '';
    let results = [];
    let flavor = null;
    let ownReview = null;
    let isSignedIn = false;
    let editingReviewId = null;
    let formErrors = {};
    let pendingEditValues = null;

    const render = () => {
      if (!flavor) {
        element.innerHTML = renderFlavorPicker({ q, results });
        bindPicker();
        return;
      }

      const hasEditableOwnReview = (flavor.reviews || []).some(r => r.canEdit === true);
      const ownStatus = ownReview && ownReview.review ? ownReview.review.status : null;

      let actionSection = '';
      if (editingReviewId) {
        const own = (flavor.reviews || []).find(r => r.id === editingReviewId) || {};
        const values = pendingEditValues || { rating: own.rating, text: own.text };
        actionSection = renderEditForm(values, { errors: formErrors });
      } else if (!isSignedIn) {
        actionSection = html`<p>You must be signed in to leave a review.</p>`;
      } else if (ownStatus === 'hidden') {
        actionSection = html`<p>Your review is locked while it's under review by staff.</p>`;
      } else if (!hasEditableOwnReview && (ownReview === null || ownReview.review === null)) {
        actionSection = renderSubmitForm({ errors: formErrors });
      }

      const reviewItems = (flavor.reviews || []).map(r => (editingReviewId === r.id ? '' : renderReviewItem(r)));

      element.innerHTML = html`
        <div class="stack">
          <button type="button" data-action="back">&larr; Back to search</button>
          <div class="card stack">
            <h2>${flavor.name}</h2>
            <p>${flavor.description}</p>
            <ul class="stack">${reviewItems}</ul>
            ${actionSection}
          </div>
        </div>
      `;
      bindPanel();
    };

    function bindPicker() {
      const form = element.querySelector('#flavor-search-form');
      const input = element.querySelector('#flavor-search-input');
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        await search(input.value);
      });
      input.addEventListener('input', async () => {
        await search(input.value);
      });
      element.querySelectorAll('[data-action="pick-flavor"]').forEach(btn => {
        btn.addEventListener('click', async () => {
          await pickFlavor(btn.getAttribute('data-flavor-id'));
        });
      });
    }

    async function search(value) {
      q = value;
      if (q.trim() === '') {
        results = [];
        render();
        return;
      }
      results = await ctx.api.get(`/api/flavors?q=${encodeURIComponent(q)}`);
      render();
    }

    async function pickFlavor(id) {
      const me = await ctx.api.get('/api/auth/me');
      isSignedIn = Boolean(me.signedIn);
      flavor = await ctx.api.get(`/api/flavors/${id}`);
      ownReview = isSignedIn ? await ctx.api.get(`/api/flavors/${id}/my-review`) : null;
      editingReviewId = null;
      formErrors = {};
      pendingEditValues = null;
      render();
    }

    function bindPanel() {
      element.querySelector('[data-action="back"]').addEventListener('click', () => {
        flavor = null;
        ownReview = null;
        render();
      });

      const reviewForm = element.querySelector('#review-form');
      if (reviewForm) {
        bindCharCount(reviewForm);
        reviewForm.addEventListener('submit', onSubmitReview);
      }

      const editForm = element.querySelector('#edit-review-form');
      if (editForm) {
        bindCharCount(editForm);
        editForm.addEventListener('submit', onSaveEdit);
        editForm.querySelector('[data-action="cancel"]').addEventListener('click', () => {
          editingReviewId = null;
          pendingEditValues = null;
          render();
        });
      }

      element.querySelectorAll('[data-action="edit"]').forEach(btn => {
        btn.addEventListener('click', () => {
          editingReviewId = btn.getAttribute('data-review-id');
          formErrors = {};
          pendingEditValues = null;
          render();
        });
      });

      element.querySelectorAll('[data-action="delete"]').forEach(btn => {
        btn.addEventListener('click', async () => {
          if (!window.confirm('Delete your review? This cannot be undone.')) return;
          await ctx.api.del(`/api/reviews/${btn.getAttribute('data-review-id')}`);
          ctx.toast('Review deleted.', 'success');
          ctx.events.emit('review:changed');
          await refreshFlavor();
        });
      });
    }

    function bindCharCount(form) {
      const textarea = form.querySelector('textarea[name="text"]');
      const counter = form.querySelector('#char-count');
      textarea.addEventListener('input', () => {
        counter.textContent = formatCharCount(textarea.value);
      });
    }

    async function refreshFlavor() {
      flavor = await ctx.api.get(`/api/flavors/${flavor.id}`);
      ownReview = isSignedIn ? await ctx.api.get(`/api/flavors/${flavor.id}/my-review`) : null;
      editingReviewId = null;
      formErrors = {};
      pendingEditValues = null;
      render();
    }

    function classifyError(message) {
      return /rating/i.test(message) ? { rating: message } : { text: message };
    }

    async function onSubmitReview(event) {
      event.preventDefault();
      try {
        await ctx.api.post(`/api/flavors/${flavor.id}/reviews`, formData(event.target));
        ctx.toast('Review submitted.', 'success');
        ctx.events.emit('review:changed');
        await refreshFlavor();
      } catch (err) {
        ctx.toast(err.message, 'error');
        formErrors = classifyError(err.message);
        render();
      }
    }

    async function onSaveEdit(event) {
      event.preventDefault();
      const reviewId = editingReviewId;
      const data = formData(event.target);
      try {
        await ctx.api.patch(`/api/reviews/${reviewId}`, data);
        ctx.toast('Review updated.', 'success');
        ctx.events.emit('review:changed');
        await refreshFlavor();
      } catch (err) {
        ctx.toast(err.message, 'error');
        formErrors = classifyError(err.message);
        pendingEditValues = { rating: Number(data.rating), text: data.text };
        render();
      }
    }

    render();
  },
};

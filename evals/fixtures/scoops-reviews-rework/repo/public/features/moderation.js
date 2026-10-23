// Staff: Moderation tab. Lists every review regardless of status and lets staff hide, unhide or
// remove a review, with an optional reason.
import { html } from '../lib/ui.js';

export function renderAccessDenied() {
  return html`<div class="card"><p>Staff access required</p></div>`;
}

function reasonInput(review) {
  return html`<input type="text" name="reason" data-id="${review.id}">`;
}

function actionsFor(review) {
  if (review.status === 'visible') {
    return html`
      <button data-action="hide-review" data-id="${review.id}" class="btn">Hide</button>
      <button data-action="remove-review" data-id="${review.id}" class="btn">Remove</button>
    `;
  }
  if (review.status === 'hidden') {
    return html`
      <button data-action="unhide-review" data-id="${review.id}" class="btn">Unhide</button>
      <button data-action="remove-review" data-id="${review.id}" class="btn">Remove</button>
    `;
  }
  return '';
}

export function renderModerationTable(reviews) {
  if (reviews.length === 0) {
    return html`<div class="card empty"><p>No reviews to moderate</p></div>`;
  }
  return html`
    <table class="table">
      <thead>
        <tr>
          <th>Flavor</th>
          <th>Author</th>
          <th>Rating</th>
          <th>Review</th>
          <th>Status</th>
          <th>Reason</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody>
        ${reviews.map(review => html`
          <tr data-id="${review.id}">
            <td>${review.flavorName}</td>
            <td>${review.authorDisplayName}</td>
            <td>${review.rating}</td>
            <td>${review.text ?? ''}</td>
            <td><span class="badge">${review.status}</span></td>
            <td>
              ${review.moderationReason ? html`<p>${review.moderationReason}</p>` : ''}
              ${reasonInput(review)}
            </td>
            <td>${actionsFor(review)}</td>
          </tr>
        `)}
      </tbody>
    </table>
  `;
}

export default {
  id: 'moderation',
  title: 'Staff: Moderation',
  order: 30,
  async mount(element, ctx) {
    let reviews = [];
    let authUnsubscribe = null;

    const renderDenied = () => {
      element.innerHTML = renderAccessDenied();
    };

    const render = () => {
      element.innerHTML = renderModerationTable(reviews);
      wire();
    };

    const refresh = async () => {
      const result = await ctx.api.get('/api/moderation/reviews');
      reviews = result.reviews;
      render();
    };

    const reasonFor = id => element.querySelector(`input[name="reason"][data-id="${id}"]`)?.value || undefined;

    const wire = () => {
      element.querySelectorAll('[data-action="hide-review"]').forEach(button => {
        button.addEventListener('click', async () => {
          const id = button.dataset.id;
          try {
            await ctx.api.post(`/api/moderation/reviews/${id}/hide`, { reason: reasonFor(id) });
            await refresh();
            ctx.toast('Hidden', 'success');
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });

      element.querySelectorAll('[data-action="unhide-review"]').forEach(button => {
        button.addEventListener('click', async () => {
          const id = button.dataset.id;
          try {
            await ctx.api.post(`/api/moderation/reviews/${id}/unhide`);
            await refresh();
            ctx.toast('Unhidden', 'success');
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });

      element.querySelectorAll('[data-action="remove-review"]').forEach(button => {
        button.addEventListener('click', async () => {
          const id = button.dataset.id;
          try {
            await ctx.api.post(`/api/moderation/reviews/${id}/remove`, { reason: reasonFor(id) });
            await refresh();
            ctx.toast('Removed', 'success');
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });
    };

    const onAuthChanged = async ({ isStaff }) => {
      if (isStaff) await refresh();
      else renderDenied();
    };

    const { isStaff } = await ctx.api.get('/api/auth/me');
    if (isStaff) await refresh();
    else renderDenied();

    authUnsubscribe = ctx.events.on('auth:changed', onAuthChanged);

    return () => {
      authUnsubscribe?.();
    };
  },
};

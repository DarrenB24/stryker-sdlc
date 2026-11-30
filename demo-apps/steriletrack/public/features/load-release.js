// FR-017: a user other than the creator releases a qualifying load; its trays become Sterile.
import { html } from '../lib/ui.js';

export function renderRelease(load, canRelease) {
  if (!load) {
    return html`<p class="empty">Select a load above to release it.</p>`;
  }
  if (load.status !== 'open') {
    return html`<p class="empty">This load cannot be released (status: ${load.status}).</p>`;
  }
  if (!canRelease) {
    return html`
      <div class="stack">
        <p class="field-error">Release is refused because you created this load — ask another user to release it</p>
        <button id="release-load-btn" class="btn primary" disabled>Release load</button>
      </div>`;
  }
  return html`
    <div class="stack">
      <p class="muted">Releasing marks this load's trays Sterile.</p>
      <button id="release-load-btn" class="btn primary">Release load</button>
    </div>`;
}

export default {
  id: 'load-release',
  screen: 'loads',
  title: 'Release load',
  order: 40,
  async mount(element, ctx) {
    let currentLoadId = null;

    const render = (load, canRelease) => {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Release load</h2>
            <p class="muted">Release a load whose results all pass; its trays become Sterile.</p>
          </div>
          <div id="load-release-body">${renderRelease(load, canRelease)}</div>
          <div class="field-error" id="load-release-error"></div>
        </div>
      `;
      wire();
    };

    const wire = () => {
      const button = element.querySelector('#release-load-btn');
      const errorEl = element.querySelector('#load-release-error');
      if (!button) return;
      button.addEventListener('click', async () => {
        if (!currentLoadId) return;
        errorEl.textContent = '';
        try {
          await ctx.api.post('/api/loads/' + currentLoadId + '/release');
          ctx.toast('Load released — its trays are now Sterile.', 'success');
          ctx.events.emit('loads:changed');
          await refresh();
        } catch (err) {
          errorEl.textContent = err.message;
        }
      });
    };

    const refresh = async () => {
      if (!currentLoadId) return;
      const [{ loads }, eligibility] = await Promise.all([
        ctx.api.get('/api/loads'),
        ctx.api.get('/api/loads/' + currentLoadId + '/release'),
      ]);
      const load = loads.find(l => l.id === currentLoadId);
      render(load, eligibility.canRelease);
    };

    ctx.events.on('load:selected', async loadId => {
      currentLoadId = loadId;
      await refresh();
    });

    render(null, true);
  },
};

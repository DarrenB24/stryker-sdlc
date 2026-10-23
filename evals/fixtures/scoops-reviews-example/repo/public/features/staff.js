// Staff tools: add a flavor to the catalog, hide/show flavors, and moderate reviews.
// Everything here calls staff-only endpoints; a non-staff visitor just sees a sign-in hint.
export default {
  id: 'staff',
  title: 'Staff',
  order: 30,
  async mount(el, ctx) {
    const { api, toast, html, events } = ctx;
    let me = null;
    try { me = await api.get('/api/me'); } catch { me = null; }

    if (!me || me.role !== 'staff') {
      el.innerHTML = html`<div class="card empty"><h2>Staff only</h2>
        <p class="muted">Sign in as staff (admin@example.com) on the Account tab to manage flavors and moderate reviews.</p></div>`;
      return;
    }

    async function render() {
      let flavors = [];
      try { flavors = await api.get('/api/flavors?show_hidden=true'); } catch (e) { toast(e.message, 'error'); }
      el.innerHTML = html`
        <form id="add" class="card">
          <h2>Add a flavor</h2>
          <input name="name" required placeholder="Flavor name" aria-label="Flavor name">
          <textarea name="description" rows="2" placeholder="Description"></textarea>
          <input name="tags" placeholder="Tags, comma separated (e.g. vegan, seasonal)" aria-label="Tags">
          <button type="submit">Add flavor</button>
        </form>
        <div class="card">
          <h2>Catalog &amp; moderation</h2>
          <div class="staff-list">${flavors.length ? flavors.map(f => html`
            <div class="staff-flavor ${f.hidden ? 'hidden-review' : ''}">
              <div><strong>${f.name}</strong> <small class="muted">${(f.average_rating || 0).toFixed(2)}★</small> ${f.hidden ? html`<span class="tag warn">hidden</span>` : ''}</div>
              <button class="link" data-flavor="${f.id}" data-hidden="${f.hidden}">${f.hidden ? 'Unhide' : 'Hide'} flavor</button>
              <button class="link" data-reviews="${f.id}">Moderate reviews</button>
              <div class="mod" id="mod-${f.id}"></div>
            </div>`) : html`<p class="muted">No flavors yet — add one above.</p>`}</div>
        </div>`;

      el.querySelector('#add').addEventListener('submit', async e => {
        e.preventDefault();
        const tags = e.target.tags.value.split(',').map(t => t.trim()).filter(Boolean);
        try {
          await api.post('/api/flavors', { name: e.target.name.value, description: e.target.description.value, tags });
          toast('Flavor added', 'success'); events.emit('flavors:changed'); render();
        } catch (err) { toast(err.message, 'error'); }
      });
      for (const btn of el.querySelectorAll('[data-flavor]')) btn.addEventListener('click', async () => {
        try {
          await api.patch('/api/flavors/' + btn.dataset.flavor, { hidden: btn.dataset.hidden !== 'true' });
          events.emit('flavors:changed'); render();
        } catch (err) { toast(err.message, 'error'); }
      });
      for (const btn of el.querySelectorAll('[data-reviews]')) btn.addEventListener('click', async () => {
        const box = el.querySelector('#mod-' + btn.dataset.reviews);
        let reviews = [];
        try { reviews = await api.get('/api/reviews?flavor_id=' + btn.dataset.reviews); } catch (e) { toast(e.message, 'error'); return; }
        box.innerHTML = reviews.length ? html`${reviews.map(r => html`
          <div class="review ${r.hidden ? 'hidden-review' : ''}">
            <span><strong>${r.author_id}</strong> ${'★'.repeat(r.rating)} — ${r.text || ''}</span>
            <button class="link" data-review="${r.id}" data-rhidden="${r.hidden}">${r.hidden ? 'Unhide' : 'Hide'}</button>
          </div>`)}` : html`<p class="muted">No reviews.</p>`;
        for (const rb of box.querySelectorAll('[data-review]')) rb.addEventListener('click', async () => {
          try { await api.patch('/api/reviews/' + rb.dataset.review, { hidden: rb.dataset.rhidden !== 'true' }); rb.click(); events.emit('flavors:changed'); }
          catch (err) { toast(err.message, 'error'); }
          finally { btn.click(); }
        });
      });
    }

    await render();
    const off = events.on('auth:changed', () => location.reload());
    return () => off();
  },
};

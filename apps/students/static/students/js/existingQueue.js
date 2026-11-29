(() => {
  const cards = [...document.querySelectorAll('[data-existing-queue]')];
  const dialog = document.getElementById('leaveQueueDialog');
  if (!cards.length || !dialog) return;
  const confirm = dialog.querySelector('[data-confirm-leave]');
  const stay = dialog.querySelector('[data-stay-queue]');
  const dialogError = dialog.querySelector('[data-leave-error]');
  const versions = new WeakMap();
  const pending = new WeakSet();
  const resolved = new WeakSet();
  let target = null;
  let leaving = false;
  async function request(url, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(url, {credentials:'same-origin', cache:'no-store', ...options, signal:controller.signal});
      if (response.redirected) throw new Error('Please reload and sign in again.');
      const data = await response.json();
      if (!response.ok) {
        const error = new Error(data.error || 'Unable to update this queue. Please try again.');
        error.status = response.status; throw error;
      }
      return data;
    } finally { clearTimeout(timeout); }
  }
  function display(card, data) {
    const active = data.status === 'waiting' || data.status === 'called';
    card.querySelector('[data-queue-status]').textContent = data.status_label || ({waiting:'Waiting',called:'Called to Office',completed:'Completed',cancelled:'Cancelled'})[data.status] || data.status;
    card.querySelector('[data-queue-position]').textContent = active ? data.position : '—';
    const note = card.querySelector('[data-queue-note]');
    note.hidden = !data.faculty_note; note.querySelector('span').textContent = data.faculty_note || '';
    card.querySelector('[data-leave-queue]').hidden = !active;
    card.querySelector('[data-queue-ended]').hidden = active;
    card.querySelector('[data-queue-error]').hidden = true;
    if (!active) {
      resolved.add(card);
      if (dialog.open && target === card) dialog.close();
      if (!card.hasAttribute('data-queue-details')) {
        const section = card.closest('[data-existing-queue-section]');
        card.remove();
        if (section && !section.querySelector('[data-existing-queue]')) section.hidden = true;
      }
    }
  }
  async function refresh(card) {
    if (pending.has(card) || resolved.has(card) || !card.isConnected) return;
    const version = versions.get(card) || 0;
    try {
      const data = await request(card.dataset.statusUrl);
      if ((versions.get(card) || 0) === version && !pending.has(card) && !resolved.has(card) && card.isConnected) display(card, data);
    } catch (error) {
      if (pending.has(card) || resolved.has(card) || !card.isConnected) return;
      const feedback = card.querySelector('[data-queue-error]');
      feedback.textContent = error.name === 'AbortError' ? 'Queue refresh timed out. Please try refreshing the page.' : error.message;
      feedback.hidden = false;
    }
  }
  cards.forEach(card => {
    card.querySelector('[data-leave-queue]').addEventListener('click', () => {
      if (leaving || resolved.has(card)) return;
      target = card; dialogError.hidden = true; dialog.showModal();
    });
    refresh(card);
  });
  stay.addEventListener('click', () => { if (!leaving) dialog.close(); });
  dialog.addEventListener('cancel', event => { if (leaving) event.preventDefault(); });
  confirm.addEventListener('click', async () => {
    if (!target || leaving) return;
    const card = target;
    leaving = true; pending.add(card); versions.set(card, (versions.get(card) || 0) + 1);
    confirm.disabled = stay.disabled = true; confirm.textContent = 'Leaving…';
    dialogError.hidden = true;
    try {
      const data = await request(card.dataset.cancelUrl, {method:'POST', headers:{'Content-Type':'application/json',
        'X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]')?.value || ''}, body:JSON.stringify({action:'cancel'})});
      display(card, data);
      if (dialog.open) dialog.close();
    } catch (error) {
      dialogError.textContent = error.name === 'AbortError' ? 'The request timed out. Check the queue status before trying again.' : error.message;
      dialogError.hidden = false;
    } finally {
      leaving = false; pending.delete(card); confirm.disabled = stay.disabled = false; confirm.textContent = 'Leave queue';
      await refresh(card);
    }
  });
  setInterval(() => { if (!document.hidden) cards.forEach(refresh); }, 10000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) cards.forEach(refresh); });
})();

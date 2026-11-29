(() => {
  'use strict';
  const card = document.querySelector('.shared-window-card');
  if (!card || !window.fetch) return;
  let pending = false;
  function updateSelection() {
    const items = [...card.querySelectorAll('input[name="faculty"]')];
    const all = card.querySelector('[data-select-all-faculty]');
    if (!all) return;
    const visible = items.filter(item => !item.closest('label').hidden);
    const count = items.filter(item => item.checked).length;
    const visibleCount = visible.filter(item => item.checked).length;
    all.checked = visible.length > 0 && visibleCount === visible.length;
    all.indeterminate = visibleCount > 0 && visibleCount < visible.length;
    all.disabled = visible.length === 0;
    card.querySelectorAll('[data-faculty-selection-count]').forEach(item => { item.textContent = `${count} selected`; });
  }
  function initializePicker() {
    card.querySelector('.shared-window-picker-dialog')?.addEventListener('close', () => {
      card.querySelector('.shared-window-picker-trigger')?.setAttribute('aria-expanded', 'false');
    });
    updateSelection();
    card.dispatchEvent(new Event('plannerupdated'));
  }
  function showHelp(open) {
    const tooltip = card.querySelector('.shared-window-tooltip');
    if (tooltip) tooltip.hidden = !open;
    card.querySelector('.shared-window-help-button')?.setAttribute('aria-expanded', String(open));
  }
  card.addEventListener('mouseover', event => { if (event.target.closest('.shared-window-help')) showHelp(true); });
  card.addEventListener('mouseout', event => {
    const help = event.target.closest('.shared-window-help');
    if (help && !help.contains(event.relatedTarget) && !help.contains(document.activeElement)) showHelp(false);
  });
  card.addEventListener('focusin', event => { if (event.target.closest('.shared-window-help')) showHelp(true); });
  card.addEventListener('focusout', event => {
    const help = event.target.closest('.shared-window-help');
    if (help && !help.contains(event.relatedTarget)) showHelp(false);
  });
  document.addEventListener('click', event => { if (!event.target.closest('.shared-window-help')) showHelp(false); });
  card.addEventListener('keydown', event => { if (event.key === 'Escape') showHelp(false); });
  card.addEventListener('change', event => {
    if (event.target.matches('[data-roster-college], [data-roster-department]')) {
      const college = card.querySelector('[data-roster-college]')?.value || '';
      const department = card.querySelector('[data-roster-department]')?.value || '';
      card.querySelectorAll('input[name="faculty"]').forEach(item => {
        item.closest('label').hidden = Boolean((college && item.dataset.college !== college) || (department && item.dataset.department !== department));
      });
      card.querySelector('[data-select-all-label]').textContent = college || department ? 'Select all shown' : 'Select all';
    }
    if (event.target.matches('[data-select-all-faculty]')) {
      card.querySelectorAll('input[name="faculty"]').forEach(item => { if (!item.closest('label').hidden) item.checked = event.target.checked; });
    }
    updateSelection();
  });
  initializePicker();
  card.addEventListener('click', event => {
    if (event.target.closest('[data-clear-faculty]')) {
      card.querySelectorAll('input[name="faculty"]').forEach(item => { item.checked = false; });
      updateSelection(); return;
    }
    const picker = card.querySelector('.shared-window-picker-dialog');
    const trigger = event.target.closest('.shared-window-picker-trigger');
    if (trigger) {
      picker.showModal();
      trigger.setAttribute('aria-expanded', 'true');
      return;
    }
    if (event.target.closest('[data-close-faculty-picker]')) { picker.close(); return; }
    if (event.target === picker) {
      const bounds = picker.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) picker.close();
      return;
    }
    if (event.target.closest('.shared-window-help-button')) { showHelp(true); return; }
    const button = event.target.closest('.shared-window-tabs button');
    if (!button || pending) return;
    card.querySelectorAll('.shared-window-tabs button').forEach(item => {
      item.setAttribute('aria-pressed', String(item === button));
    });
    card.querySelectorAll('.shared-window-result').forEach(panel => {
      panel.hidden = panel.id !== button.getAttribute('aria-controls');
    });
  });
  card.addEventListener('submit', async event => {
    const form = event.target;
    if (!form.matches('.shared-window-form')) return;
    event.preventDefault();
    if (pending) return;
    pending = true;
    const button = form.querySelector('button[type="submit"]');
    const loading = card.querySelector('.shared-window-loading');
    const error = card.querySelector('.shared-window-error');
    button.disabled = true;
    error.hidden = true;
    loading.hidden = false;
    card.setAttribute('aria-busy', 'true');
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 30000);
    try {
      const url = new URL(card.dataset.endpoint, window.location.origin);
      url.search = new URLSearchParams(new FormData(form)).toString();
      const response = await fetch(url, {
        credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
        headers: { Accept: 'application/json' },
      });
      if (response.redirected) throw new Error('Please reload the page and sign in again.');
      const payload = await response.json();
      if ((response.ok || response.status === 400) && typeof payload.html === 'string') {
        // HTML comes from our authenticated, autoescaped Django partial.
        card.innerHTML = payload.html;
        initializePicker();
        card.querySelector('.shared-window-form button[type="submit"]').focus();
      } else {
        throw new Error(payload.error || 'Unable to find best times. Please try again.');
      }
    } catch (failure) {
      error.textContent = failure.name === 'AbortError'
        ? 'The request took too long. Please try again.'
        : failure.message || 'Unable to find best times. Please try again.';
      error.hidden = false;
    } finally {
      window.clearTimeout(timeout);
      pending = false;
      button.disabled = false;
      loading.hidden = true;
      card.removeAttribute('aria-busy');
    }
  });
})();

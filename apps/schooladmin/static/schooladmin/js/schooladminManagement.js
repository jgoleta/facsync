(() => {
  function syncLoadingOverlay(overlay) {
    if (!overlay) return;
    const active = overlay.classList.contains('show') || overlay.getAttribute('aria-hidden') === 'false';
    const openDialog = document.querySelector('dialog[open]');
    if (active && openDialog && !openDialog.contains(overlay)) openDialog.appendChild(overlay);
    if (!active && overlay.closest('dialog')) document.body.appendChild(overlay);
  }

  document.querySelectorAll('.loading-overlay').forEach(syncLoadingOverlay);
  new MutationObserver(mutations => {
    mutations.forEach(mutation => {
      if (mutation.type !== 'attributes') return;
      syncLoadingOverlay(mutation.target);
    });
  }).observe(document.body, {subtree: true, attributes: true, attributeFilter: ['class', 'aria-hidden']});

  function getCsrfToken() {
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (input?.value) return input.value;
    const cookie = document.cookie.split('; ').find(row => row.startsWith('csrftoken='));
    return cookie ? decodeURIComponent(cookie.split('=').slice(1).join('=')) : '';
  }

  function showToast(message, isError = false) {
    document.querySelector('.management-toast')?.remove();
    const toast = document.createElement('div');
    toast.className = `management-toast show${isError ? ' error' : ''}`;
    toast.setAttribute('role', isError ? 'alert' : 'status');
    toast.setAttribute('aria-live', isError ? 'assertive' : 'polite');
    toast.innerHTML = `<div class="management-toast-content"><span class="management-toast-label">${isError ? 'Error' : 'Notice'}</span><span class="management-toast-message"></span></div><button type="button" class="management-toast-close" aria-label="Dismiss notification">&times;</button>`;
    toast.querySelector('.management-toast-message').textContent = message;
    toast.querySelector('.management-toast-close').addEventListener('click', () => toast.remove());
    // Native dialogs render in the browser top layer. Put the toast inside
    // the open dialog so it remains visible above the dialog content.
    (document.querySelector('dialog[open]') || document.body).appendChild(toast);
    window.setTimeout(() => toast.remove(), isError ? 15000 : 5000);
  }

  document.querySelectorAll('dialog').forEach((dialog) => {
    dialog.addEventListener('close', () => {
      const toast = dialog.querySelector('.management-toast');
      if (toast) document.body.appendChild(toast);
    });
  });

  window.SchoolAdminManagement = Object.freeze({ getCsrfToken, showToast });
})();

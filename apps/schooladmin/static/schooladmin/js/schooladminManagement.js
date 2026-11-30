(() => {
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
    toast.textContent = message;
    // Native dialogs render in the browser top layer. Put the toast inside
    // the open dialog so it remains visible above the dialog content.
    (document.querySelector('dialog[open]') || document.body).appendChild(toast);
    window.setTimeout(() => toast.remove(), 5000);
  }

  document.querySelectorAll('dialog').forEach((dialog) => {
    dialog.addEventListener('close', () => {
      const toast = dialog.querySelector('.management-toast');
      if (toast) document.body.appendChild(toast);
    });
  });

  window.SchoolAdminManagement = Object.freeze({ getCsrfToken, showToast });
})();

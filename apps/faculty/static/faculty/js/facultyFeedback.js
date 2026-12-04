(function () {
  const loadingId = "facultyLoadingOverlay";
  const toastId = "facultyToast";
  let loadingCount = 0;
  let toastTimer = null;

  function ensureLoadingOverlay() {
    let overlay = document.getElementById(loadingId);
    if (overlay) return overlay;

    overlay = document.createElement("div");
    overlay.id = loadingId;
    overlay.className = "loading-overlay";
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-live", "polite");
    overlay.setAttribute("aria-busy", "false");
    overlay.innerHTML = `
      <div class="faculty-loading-content">
        <div class="loading-spinner" aria-hidden="true"></div>
        <p id="facultyLoadingMessage">Processing...</p>
      </div>
    `;
    document.body.appendChild(overlay);
    return overlay;
  }

  function ensureToast() {
    let toast = document.getElementById(toastId);
    const host = document.querySelector("dialog[open]") || document.body;
    if (toast) {
      if (toast.parentElement !== host) host.appendChild(toast);
      return toast;
    }

    toast = document.createElement("div");
    toast.id = toastId;
    toast.className = "toast";
    toast.innerHTML = '<div class="toast-content"><span class="toast-label"></span><span class="toast-message"></span></div><button type="button" class="toast-close" aria-label="Dismiss notification">&times;</button>';
    toast.querySelector(".toast-close").addEventListener("click", () => dismissToast(toast));
    host.appendChild(toast);
    return toast;
  }

  function dismissToast(toast) {
    window.clearTimeout(toastTimer);
    toast.classList.remove("show");
  }

  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("close", () => {
      const toast = dialog.querySelector(`#${toastId}`);
      if (toast) document.body.appendChild(toast);
    });
  });

  function showLoading(message = "Processing...") {
    const overlay = ensureLoadingOverlay();
    const messageElement = document.getElementById("facultyLoadingMessage");
    loadingCount += 1;
    if (messageElement) messageElement.textContent = message;
    overlay.classList.add("show");
    overlay.setAttribute("aria-busy", "true");
  }

  function hideLoading() {
    loadingCount = Math.max(0, loadingCount - 1);
    const overlay = document.getElementById(loadingId);
    if (loadingCount || !overlay) return;
    overlay.classList.remove("show");
    overlay.setAttribute("aria-busy", "false");
  }

  function showToast(message, isError = false) {
    const toast = ensureToast();
    window.clearTimeout(toastTimer);
    toast.setAttribute("role", isError ? "alert" : "status");
    toast.setAttribute("aria-live", isError ? "assertive" : "polite");
    toast.querySelector(".toast-label").textContent = isError ? "Error" : "Notice";
    toast.querySelector(".toast-message").textContent = message;
    toast.classList.toggle("error", isError);
    toast.classList.add("show");
    toastTimer = window.setTimeout(() => dismissToast(toast), isError ? 15000 : 5000);
  }

  window.facultyFeedback = {
    showLoading,
    hideLoading,
    showToast,
  };
})();

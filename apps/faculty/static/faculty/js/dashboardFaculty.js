document.addEventListener('DOMContentLoaded', () => {
    const facultyFeedback = window.facultyFeedback;
    const calendarReady = document.body.dataset.calendarReady === 'true';
    const calendarProfileUrl = document.body.dataset.calendarProfileUrl || '/faculty/profile/';
    const calendarConnectionModal = document.getElementById('calendarConnectionModal');
    const cancelCalendarConnection = document.getElementById('cancelCalendarConnection');
    const openCalendarConnection = document.getElementById('openCalendarConnection');
    let calendarConnectionResolver = null;

    function closeCalendarConnection(confirmed) {
        calendarConnectionModal?.classList.add('hidden');
        const resolve = calendarConnectionResolver;
        calendarConnectionResolver = null;
        resolve?.(confirmed);
    }

    function showCalendarConnectionConfirmation() {
        if (!calendarConnectionModal) return Promise.resolve(false);
        calendarConnectionModal.classList.remove('hidden');
        openCalendarConnection?.focus();
        return new Promise((resolve) => { calendarConnectionResolver = resolve; });
    }

    cancelCalendarConnection?.addEventListener('click', () => closeCalendarConnection(false));
    openCalendarConnection?.addEventListener('click', () => closeCalendarConnection(true));
    calendarConnectionModal?.addEventListener('click', (event) => {
        if (event.target === calendarConnectionModal) closeCalendarConnection(false);
    });
    // --- Status Controls ---

    const statusButtons = document.querySelectorAll('.status-btn');
    const updateStatusButton = document.getElementById('updateStatusBtn');
    const statusMessage = document.getElementById('statusMessage');
    const statusExpiresAt = document.getElementById('statusExpiresAt');
    const liveStatusIndicator = document.getElementById('liveStatusIndicator');
    const liveStatusLabel = document.getElementById('liveStatusLabel');
    const liveStatusNote = document.getElementById('liveStatusNote');
    const statusFeedback = document.getElementById('statusFeedback');
    const updateStatusLabel = document.getElementById('updateStatusLabel');
    const statusModeLabel = document.getElementById('statusModeLabel');
    const automaticStatusToggle = document.getElementById('automaticStatusToggle');
    const dailyCheckInModal = document.getElementById('dailyCheckInModal');
    const dailyCheckInFeedback = document.getElementById('dailyCheckInFeedback');
    const refreshConsultationsButton = document.getElementById('refreshConsultations');
    const toggleConsultationRequestsButton = document.getElementById('toggleConsultationRequests');
    const consultationRequestContent = document.getElementById('consultationRequestContent');
    const consultationRequestList = document.querySelector('.consultation-request-list');
    const consultationRequestsOpenKey = 'facultyConsultationRequestsOpen';
    const completedModal = document.getElementById('completedConsultationsModal');
    const openCompletedModalButton = document.getElementById('openCompletedConsultations');
    const closeCompletedModalButton = document.getElementById('closeCompletedConsultations');
    const completedConsultationList = document.querySelector('.completed-consultation-list');
    const completedConsultationPagination = document.getElementById('completedConsultationPagination');
    const COMPLETED_CONSULTATIONS_PER_PAGE = 8;
    let completedConsultationPage = 1;
    const completedConsultationCount = document.getElementById('completedConsultationCount');
    let selectedStatus = document.querySelector('.status-btn.active')?.dataset.status || 'not_set';

    consultationRequestList?.addEventListener('toggle', event => {
        const details = event.target;
        if (!(details instanceof HTMLDetailsElement) || !details.matches('.faculty-request-details')) return;
        const item = details.closest('.request-item');
        const panel = details.querySelector('.faculty-request-details-panel');
        item?.classList.toggle('details-open', details.open);
        if (!details.open) {
            item?.classList.remove('details-open-up');
            if (panel) panel.style.maxHeight = '';
            return;
        }
        consultationRequestList.querySelectorAll('.faculty-request-details[open]').forEach(other => {
            if (other !== details) other.open = false;
        });
        window.requestAnimationFrame(() => {
            if (!details.open || !item || !panel) return;
            const bounds = item.getBoundingClientRect();
            const roomBelow = window.innerHeight - bounds.bottom - 16;
            const roomAbove = bounds.top - 16;
            const desiredHeight = Math.min(panel.scrollHeight, window.innerHeight * 0.55, 460);
            const openAbove = roomBelow < desiredHeight && roomAbove > roomBelow;
            item.classList.toggle('details-open-up', openAbove);
            const availableRoom = openAbove ? roomAbove : roomBelow;
            panel.style.maxHeight = `${Math.max(120, Math.min(window.innerHeight * 0.55, 460, availableRoom - 16))}px`;
        });
    }, true);

    document.addEventListener('pointerdown', event => {
        consultationRequestList?.querySelectorAll('.faculty-request-details[open]').forEach(details => {
            const item = details.closest('.request-item');
            if (!item?.contains(event.target)) details.open = false;
        });
    });

    document.addEventListener('keydown', event => {
        if (document.querySelector('dialog[open], .modal-overlay:not(.hidden)')) return;
        const details = consultationRequestList?.querySelector('.faculty-request-details[open]');
        if (!details) return;
        if (event.key === 'Escape') {
            details.open = false;
            details.querySelector('summary')?.focus();
            event.preventDefault();
            return;
        }
    });

    toggleConsultationRequestsButton?.addEventListener('click', () => {
        const expanded = toggleConsultationRequestsButton.getAttribute('aria-expanded') !== 'true';
        toggleConsultationRequestsButton.setAttribute('aria-expanded', String(expanded));
        toggleConsultationRequestsButton.textContent = expanded ? 'Hide requests' : 'Show requests';
        if (consultationRequestContent) consultationRequestContent.hidden = !expanded;
        sessionStorage.setItem(consultationRequestsOpenKey, String(expanded));
    });

    if (sessionStorage.getItem(consultationRequestsOpenKey) === 'true' && consultationRequestContent) {
        consultationRequestContent.hidden = false;
        toggleConsultationRequestsButton?.setAttribute('aria-expanded', 'true');
        if (toggleConsultationRequestsButton) toggleConsultationRequestsButton.textContent = 'Hide requests';
    }

    if (statusExpiresAt?.dataset.currentExpiry) {
        const expiry = new Date(statusExpiresAt.dataset.currentExpiry);
        const localExpiry = new Date(expiry.getTime() - expiry.getTimezoneOffset() * 60000);
        statusExpiresAt.value = localExpiry.toISOString().slice(0, 16);
        if (statusModeLabel) {
            statusModeLabel.textContent = `Until ${expiry.toLocaleString([], {
                dateStyle: 'medium', timeStyle: 'short',
            })}`;
        }
    }

    // Retrieve the CSRF token required by dashboard API requests.
    function getCsrfToken() {
        const cookie = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='));
        return cookie ? decodeURIComponent(cookie.split('=')[1]) : '';
    }

    // Convert the API status value into the value used by the status buttons.
    function statusButtonValue(status) {
        return status === 'virtual_only' ? 'virtual' : status === 'on_leave' ? 'on-leave' : status;
    }

    // Update the dashboard status controls with the latest API response.
    function updateStatusPresentation(data) {
        const buttonStatus = statusButtonValue(data.status);
        statusButtons.forEach((button) => {
            const active = button.dataset.status === buttonStatus;
            button.classList.toggle('active', active);
            button.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
        selectedStatus = buttonStatus;
        liveStatusIndicator.className = `status-indicator ${data.status_css_class}`;
        liveStatusLabel.textContent = data.label;
        liveStatusNote.textContent = data.note || 'No status note set.';
        if (statusModeLabel) {
            const expiryLabel = data.expires_at
                ? ` until ${new Date(data.expires_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}`
                : '';
            statusModeLabel.textContent = data.daily_check_in_override_until
                ? 'Daily check-in: unavailable until midnight'
                : data.manual_override
                ? `Until${expiryLabel}`
                : '';
        }
        if (statusExpiresAt && !data.expires_at) statusExpiresAt.value = '';
        if (automaticStatusToggle) {
            const enabled = !data.manual_override && !data.daily_check_in_override_until;
            automaticStatusToggle.dataset.enabled = String(enabled);
            automaticStatusToggle.dataset.currentStatus = data.status;
            automaticStatusToggle.setAttribute('aria-checked', String(enabled));
            const stateLabel = document.getElementById('automaticStatusState');
            if (stateLabel) stateLabel.textContent = enabled ? 'On' : 'Off';
        }
    }

    function closeDailyCheckIn() {
        dailyCheckInModal?.classList.add('hidden');
        document.body.style.overflow = '';
    }

    if (dailyCheckInModal?.dataset.required === 'true') {
        dailyCheckInModal.classList.remove('hidden');
        document.body.style.overflow = 'hidden';
    }

    dailyCheckInModal?.querySelectorAll('[data-check-in-answer]').forEach((button) => {
        button.addEventListener('click', async () => {
            const buttons = dailyCheckInModal.querySelectorAll('[data-check-in-answer]');
            buttons.forEach((item) => { item.disabled = true; });
            if (dailyCheckInFeedback) dailyCheckInFeedback.textContent = 'Saving your check-in...';
            try {
                const response = await fetch('/faculty/api/daily-check-in/', {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': getCsrfToken(),
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({ at_office: button.dataset.checkInAnswer === 'true' }),
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to save your check-in.');
                updateStatusPresentation(data);
                closeDailyCheckIn();
                facultyFeedback?.showToast(data.at_office ? 'Check-in recorded.' : 'You are marked unavailable for today.');
            } catch (error) {
                if (dailyCheckInFeedback) {
                    dailyCheckInFeedback.className = 'status-feedback error';
                    dailyCheckInFeedback.textContent = error.message;
                }
                buttons.forEach((item) => { item.disabled = false; });
            }
        });
    });

    // Track which status the faculty member selected before saving it.
    statusButtons.forEach((button) => {
        button.addEventListener('click', () => {
            statusButtons.forEach((item) => item.classList.remove('active'));
            button.classList.add('active');
            statusButtons.forEach((item) => item.setAttribute('aria-pressed', item === button ? 'true' : 'false'));
            selectedStatus = button.dataset.status;
        });
    });

    // Save a manually selected faculty status and its note.
    if (updateStatusButton) {
        updateStatusButton.addEventListener('click', async () => {
            updateStatusButton.disabled = true;
            if (automaticStatusToggle) automaticStatusToggle.disabled = true;
            updateStatusButton.classList.add('is-saving');
            facultyFeedback?.showLoading('Updating your status...');
            if (updateStatusLabel) updateStatusLabel.textContent = 'Saving...';
            statusFeedback.className = 'status-feedback';
            statusFeedback.textContent = '';
            try {
                const response = await fetch('/faculty/api/status/', {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': getCsrfToken(),
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        status: selectedStatus,
                        note: statusMessage?.value || '',
                        manual_override: true,
                        expires_at: statusExpiresAt?.value
                            ? new Date(statusExpiresAt.value).toISOString()
                            : null,
                    }),
                });
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Unable to update status.');

                updateStatusPresentation(data);
                statusFeedback.className = 'status-feedback';
                statusFeedback.textContent = '';
                if (updateStatusLabel) updateStatusLabel.textContent = 'Updated';
                window.setTimeout(() => { if (updateStatusLabel) updateStatusLabel.textContent = 'Update status'; }, 1500);
            } catch (error) {
                statusFeedback.className = 'status-feedback error';
                statusFeedback.textContent = error.message;
                facultyFeedback?.showToast(error.message, true);
                if (updateStatusLabel) updateStatusLabel.textContent = 'Update status';
            } finally {
                updateStatusButton.disabled = false;
                if (automaticStatusToggle) automaticStatusToggle.disabled = false;
                updateStatusButton.classList.remove('is-saving');
                facultyFeedback?.hideLoading();
            }
        });
    }

    // Disabling holds the displayed status; enabling resumes calendar updates.
    if (automaticStatusToggle) {
        automaticStatusToggle.addEventListener('click', async () => {
            const enableAutomatic = automaticStatusToggle.dataset.enabled !== 'true';
            automaticStatusToggle.disabled = true;
            if (updateStatusButton) updateStatusButton.disabled = true;
            facultyFeedback?.showLoading(enableAutomatic ? 'Enabling automatic status...' : 'Disabling automatic status...');
            try {
                const response = await fetch('/faculty/api/status/', {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': getCsrfToken(),
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        status: automaticStatusToggle.dataset.currentStatus,
                        note: statusMessage?.value || '',
                        manual_override: !enableAutomatic,
                        expires_at: null,
                    }),
                });
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Unable to change automatic status.');
                updateStatusPresentation(data);
                statusFeedback.className = 'status-feedback';
                statusFeedback.textContent = '';
                facultyFeedback?.showToast(enableAutomatic ? 'Automatic status enabled.' : 'Automatic status disabled. Your current status is now manual.');
            } catch (error) {
                statusFeedback.className = 'status-feedback error';
                statusFeedback.textContent = error.message;
                facultyFeedback?.showToast(error.message, true);
            } finally {
                automaticStatusToggle.disabled = false;
                if (updateStatusButton) updateStatusButton.disabled = false;
                facultyFeedback?.hideLoading();
            }
        });
    }

    refreshConsultationsButton?.addEventListener('click', () => {
        refreshConsultationsButton.disabled = true;
        refreshConsultationsButton.classList.add('is-refreshing');
        facultyFeedback?.showLoading('Refreshing consultation requests...');
        window.location.reload();
    });

    // Show completed consultation history without leaving the dashboard.
    function setCompletedModalOpen(isOpen) {
        if (!completedModal) return;
        completedModal.classList.toggle('hidden', !isOpen);
        document.body.style.overflow = isOpen ? 'hidden' : '';
        if (isOpen) closeCompletedModalButton?.focus();
        else openCompletedModalButton?.focus();
    }

    openCompletedModalButton?.addEventListener('click', () => setCompletedModalOpen(true));
    closeCompletedModalButton?.addEventListener('click', () => setCompletedModalOpen(false));
    completedModal?.addEventListener('click', (event) => {
        if (event.target === completedModal) setCompletedModalOpen(false);
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !completedModal?.classList.contains('hidden')) {
            setCompletedModalOpen(false);
        }
        if (event.key === 'Escape' && !calendarConnectionModal?.classList.contains('hidden')) {
            closeCalendarConnection(false);
        }
    });

    function renderCompletedConsultationPagination(pageCount) {
        if (!completedConsultationPagination) return;
        completedConsultationPagination.replaceChildren();
        pageCount = Math.max(1, pageCount);
        const addPageButton = (label, page, ariaLabel) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'completed-page-button';
            button.textContent = label;
            button.setAttribute('aria-label', ariaLabel);
            button.disabled = page < 1 || page > pageCount;
            button.addEventListener('click', () => {
                completedConsultationPage = page;
                applyCompletedConsultationPagination();
            });
            completedConsultationPagination.appendChild(button);
        };
        addPageButton('‹', completedConsultationPage - 1, 'Previous completed consultation page');
        for (let page = 1; page <= pageCount; page += 1) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `completed-page-button${page === completedConsultationPage ? ' active' : ''}`;
            button.textContent = String(page);
            button.setAttribute('aria-label', `Completed consultation page ${page}`);
            button.setAttribute('aria-current', page === completedConsultationPage ? 'page' : 'false');
            button.addEventListener('click', () => {
                completedConsultationPage = page;
                applyCompletedConsultationPagination();
            });
            completedConsultationPagination.appendChild(button);
        }
        addPageButton('›', completedConsultationPage + 1, 'Next completed consultation page');
    }

    function applyCompletedConsultationPagination() {
        const items = [...(completedConsultationList?.querySelectorAll('.completed-consultation-item') || [])];
        const pageCount = Math.ceil(items.length / COMPLETED_CONSULTATIONS_PER_PAGE);
        completedConsultationPage = pageCount ? Math.min(completedConsultationPage, pageCount) : 1;
        const first = (completedConsultationPage - 1) * COMPLETED_CONSULTATIONS_PER_PAGE;
        const visible = new Set(items.slice(first, first + COMPLETED_CONSULTATIONS_PER_PAGE));
        items.forEach(item => { item.style.display = visible.has(item) ? '' : 'none'; });
        renderCompletedConsultationPagination(pageCount);
    }

    applyCompletedConsultationPagination();

    document.querySelectorAll('[data-hide-completed]').forEach((button) => {
        button.addEventListener('click', async () => {
            const item = button.closest('.completed-consultation-item');
            const requestId = item?.dataset.requestId;
            if (!requestId) return;

            button.disabled = true;
            facultyFeedback?.showLoading('Hiding completed consultation...');
            try {
                const response = await fetch(`/faculty/api/consultations/${encodeURIComponent(requestId)}/hide/`, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() },
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to hide the consultation.');

                item.remove();
                const remaining = document.querySelectorAll('.completed-consultation-item').length;
                if (openCompletedModalButton) openCompletedModalButton.textContent = `Completed (${remaining})`;
                if (completedConsultationCount) completedConsultationCount.textContent = remaining;
                if (remaining === 0) {
                    document.querySelector('.completed-consultation-list')?.insertAdjacentHTML(
                        'beforeend',
                        '<li class="completed-empty-state"><span class="completed-empty-icon" aria-hidden="true">✓</span><strong>No completed consultations yet</strong><span>Completed consultations will appear here for easy reference.</span></li>',
                    );
                }
                applyCompletedConsultationPagination();
                facultyFeedback?.showToast('Completed consultation hidden.');
            } catch (error) {
                button.disabled = false;
                facultyFeedback?.showToast(error.message, true);
            } finally {
                facultyFeedback?.hideLoading();
            }
        });
    });

    /*
            if (!remaining) completedConsultationList?.insertAdjacentHTML('beforeend', '<li class="completed-empty-state"><span class="completed-empty-icon" aria-hidden="true">✓</span><strong>No completed consultations yet</strong><span>Completed consultations will appear here for easy reference.</span></li>');
    */
    // --- Consultation Request Filtering and Actions ---

    // Filter visible consultation requests by their current status.
    const consultationStatusFilter = document.getElementById('consultationStatusFilter');
    const requestPagination = document.getElementById('facultyRequestPagination');
    const requestItems = document.querySelectorAll('.request-item:not(.empty-request)');
    const REQUESTS_PER_PAGE = 12;
    let currentRequestPage = 1;

    function renderRequestPagination(pageCount) {
        if (!requestPagination) return;
        requestPagination.replaceChildren();
        const totalPages = Math.max(1, pageCount);

        const addNavigationButton = (label, page, ariaLabel) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'faculty-request-page-button faculty-request-page-navigation';
            button.textContent = label;
            button.setAttribute('aria-label', ariaLabel);
            button.disabled = page < 1 || page > totalPages || totalPages === 1;
            button.addEventListener('click', () => {
                currentRequestPage = page;
                applyConsultationFilter();
                document.getElementById('consultation-requests')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
            requestPagination.appendChild(button);
        };

        addNavigationButton('<', currentRequestPage - 1, 'Go to previous consultation request page');
        for (let page = 1; page <= totalPages; page += 1) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `faculty-request-page-button${page === currentRequestPage ? ' active' : ''}`;
            button.textContent = String(page);
            button.setAttribute('aria-label', `Go to consultation request page ${page}`);
            button.setAttribute('aria-current', page === currentRequestPage ? 'page' : 'false');
            button.disabled = totalPages === 1;
            button.addEventListener('click', () => {
                currentRequestPage = page;
                applyConsultationFilter();
                document.getElementById('consultation-requests')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
            requestPagination.appendChild(button);
        }
        addNavigationButton('>', currentRequestPage + 1, 'Go to next consultation request page');
    }

    function applyConsultationFilter(resetPage = false) {
        if (resetPage) currentRequestPage = 1;
        const filter = consultationStatusFilter?.value || 'all';
        const matchingItems = Array.from(requestItems).filter(item => (
            filter === 'all' || item.dataset.status === filter
        ));
        const pageCount = Math.ceil(matchingItems.length / REQUESTS_PER_PAGE);
        currentRequestPage = pageCount ? Math.min(currentRequestPage, pageCount) : 1;
        const pageStart = (currentRequestPage - 1) * REQUESTS_PER_PAGE;
        const pageItems = new Set(matchingItems.slice(pageStart, pageStart + REQUESTS_PER_PAGE));
        requestItems.forEach(item => {
            item.style.display = pageItems.has(item) ? 'flex' : 'none';
        });
        renderRequestPagination(pageCount);
    }

    consultationStatusFilter?.addEventListener('change', () => applyConsultationFilter(true));
    applyConsultationFilter(true);

    // Submit the faculty decision for an individual consultation request.
    requestItems.forEach((item) => {
        const rescheduleForm = item.querySelector('[data-reschedule-form]');
        const rescheduleToggle = item.querySelector('[data-reschedule-toggle]');
        const rescheduleModal = item.querySelector('[data-reschedule-modal]');
        rescheduleToggle?.addEventListener('click', () => {
            rescheduleModal?.classList.remove('hidden');
            rescheduleForm?.querySelector('input')?.focus();
        });
        item.querySelector('[data-reschedule-cancel]')?.addEventListener('click', () => {
            rescheduleModal?.classList.add('hidden');
        });
        rescheduleModal?.addEventListener('click', (event) => {
            if (event.target === rescheduleModal) rescheduleModal.classList.add('hidden');
        });
        rescheduleForm?.addEventListener('submit', async (event) => {
            event.preventDefault();
            const submitButton = rescheduleForm.querySelector('[type="submit"]');
            submitButton.disabled = true;
            facultyFeedback?.showLoading('Rescheduling consultation...');
            try {
                const form = new FormData(rescheduleForm);
                const response = await fetch(`/faculty/api/consultations/${encodeURIComponent(item.dataset.requestId)}/`, {
                    method: 'PATCH',
                    headers: { 'X-CSRFToken': getCsrfToken(), 'Content-Type': 'application/json' },
                    body: JSON.stringify({ date: form.get('date'), start_time: form.get('start_time'), end_time: form.get('end_time') }),
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to reschedule this consultation.');
                facultyFeedback?.showToast('Consultation rescheduled. The student has been notified.');
                window.setTimeout(() => window.location.reload(), 800);
            } catch (error) {
                submitButton.disabled = false;
                facultyFeedback?.showToast(error.message, true);
            } finally {
                facultyFeedback?.hideLoading();
            }
        });
        item.querySelectorAll('[data-action]').forEach((button) => {
            button.addEventListener('click', async () => {
                const requestId = item.dataset.requestId;
                const note = item.querySelector('textarea')?.value || '';
                if (!requestId) return;
                if (button.dataset.action === 'cancelled' && !window.confirm('Cancel this approved consultation?')) return;
                if (button.dataset.action === 'approved'
                    && item.dataset.consultationType === 'online'
                    && !calendarReady) {
                    if (await showCalendarConnectionConfirmation()) {
                        window.location.href = calendarProfileUrl;
                    }
                    return;
                }

                const decidingCancellation = item.dataset.status === 'cancellation_requested';
                const actionButtons = item.querySelectorAll('[data-action]');
                actionButtons.forEach(actionButton => { actionButton.disabled = true; });
                facultyFeedback?.showLoading('Updating consultation request...');
                try {
                    // Persist the faculty decision, then reload the real request list.
                    const response = await fetch(`/faculty/api/consultations/${encodeURIComponent(requestId)}/`, {
                        method: 'POST',
                        headers: {
                            'X-CSRFToken': getCsrfToken(),
                            'Content-Type': 'application/json',
                        },
                        body: JSON.stringify({ status: button.dataset.action, faculty_note: note }),
                    });
                    const data = await response.json().catch(() => ({}));
                    if (!response.ok) {
                        if (data.calendar_connection_required) {
                            if (await showCalendarConnectionConfirmation()) {
                                window.location.href = calendarProfileUrl;
                            }
                            return;
                        }
                        throw new Error(data.error || 'Unable to update the consultation request.');
                    }
                    if (['completed', 'declined', 'cancelled'].includes(data.status)) {
                        item.remove();
                    }
                    facultyFeedback?.showToast(button.dataset.action === 'cancelled' && !decidingCancellation
                        ? 'Consultation cancelled successfully.'
                        : decidingCancellation
                        ? (data.status === 'cancelled'
                            ? 'Cancellation accepted. The appointment is cancelled.'
                            : 'Cancellation declined. The appointment remains scheduled.')
                        : 'Consultation request updated successfully.');
                    window.setTimeout(() => window.location.reload(), 800);
                } catch (error) {
                    actionButtons.forEach(actionButton => { actionButton.disabled = false; });
                    facultyFeedback?.showToast(error.message, true);
                } finally {
                    facultyFeedback?.hideLoading();
                }
            });
        });
    });
    console.log('Faculty dashboard script loaded.');
    window.setInterval(async () => {
        const pending = document.querySelectorAll('.request-meet-pending');
        for (const message of pending) {
            const item = message.closest('[data-request-id]');
            if (!item) continue;
            const response = await fetch(`/faculty/api/consultations/${encodeURIComponent(item.dataset.requestId)}/`, { cache: 'no-store' });
            if (!response.ok) continue;
            const data = await response.json();
            if (data.google_meet_link || data.calendar_sync_status === 'failed') {
                window.location.reload();
                break;
            }
        }
    }, 10000);
});
// Keep the announcement history hidden until the faculty member expands it.
(() => {
  const toggle = document.getElementById('togglePastAnnouncements');
  const modal = document.getElementById('pastAnnouncementsModal');
  const closeButton = document.getElementById('closePastAnnouncements');
  if (!toggle || !modal) return;

  const closeModal = () => {
    modal.classList.add('hidden');
    toggle.setAttribute('aria-expanded', 'false');
  };

  closeButton?.addEventListener('click', closeModal);
  modal.addEventListener('click', (event) => {
    if (event.target === modal) closeModal();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !modal.classList.contains('hidden')) closeModal();
  });

  toggle.addEventListener('click', () => {
    modal.classList.remove('hidden');
    toggle.setAttribute('aria-expanded', 'true');
    closeButton?.focus();
  });
})();

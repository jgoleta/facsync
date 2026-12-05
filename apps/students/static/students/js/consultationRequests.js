document.addEventListener('DOMContentLoaded', () => {
    const filterButtons = [...document.querySelectorAll('.request-filter')];
    const requestList = document.querySelector('.consultation-request-list');
    const requestResultCount = document.getElementById('requestResultCount');
    const requestPagination = document.getElementById('requestPagination');
    const REQUESTS_PER_PAGE = 12;
    let currentPage = 1;
    let activeFilter = 'all';
    const actionModal = document.getElementById('consultationActionModal');
    const actionTitle = document.getElementById('consultationActionTitle');
    const actionMessage = document.getElementById('consultationActionMessage');
    const cancelActionButton = document.getElementById('cancelConsultationAction');
    const confirmActionButton = document.getElementById('confirmConsultationAction');
    let resolveActionConfirmation;

    requestList?.addEventListener('toggle', event => {
        const details = event.target;
        if (!(details instanceof HTMLDetailsElement) || !details.matches('.request-details')) return;
        const item = details.closest('.request-item');
        item?.classList.toggle('details-open', details.open);
        const panel = details.querySelector('.request-details-content');
        if (!details.open) {
            item?.classList.remove('details-open-up');
            if (panel) panel.style.maxHeight = '';
            return;
        }
        requestList.querySelectorAll('.request-details[open]').forEach(other => {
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
        requestList?.querySelectorAll('.request-details[open]').forEach(details => {
            const item = details.closest('.request-item');
            if (!item?.contains(event.target)) details.open = false;
        });
    });

    document.addEventListener('keydown', event => {
        if (document.querySelector('dialog[open], .modal-overlay:not(.hidden)')) return;
        const details = requestList?.querySelector('.request-details[open]');
        if (!details) return;
        if (event.key === 'Escape') {
            details.open = false;
            details.querySelector('summary')?.focus();
            event.preventDefault();
            return;
        }
    });

    const filterGroups = {
        all: null,
        pending: ['pending', 'cancellation_requested'],
        upcoming: [],
        completed: ['completed'],
        closed: ['declined', 'cancelled'],
    };
    const filterNames = {all: 'consultation', pending: 'pending', upcoming: 'upcoming', completed: 'completed', closed: 'past or cancelled'};

    function createEmptyState(message = 'You have no visible consultation requests.') {
        const empty = document.createElement('li');
        empty.className = 'empty-state';
        const icon = document.createElement('span');
        icon.className = 'empty-state-icon';
        icon.setAttribute('aria-hidden', 'true');
        icon.textContent = '✦';
        const title = document.createElement('strong');
        title.textContent = message;
        const description = document.createElement('p');
        description.textContent = 'Browse faculty schedules to find a time that works for you.';
        const link = document.createElement('a');
        link.href = requestList?.dataset.browseUrl || '/student/dashboard/#availability-title';
        link.textContent = 'Browse faculty schedules';
        empty.append(icon, title, description, link);
        return empty;
    }

    function closeActionModal(confirmed) {
        actionModal?.classList.add('hidden');
        if (resolveActionConfirmation) {
            const resolve = resolveActionConfirmation;
            resolveActionConfirmation = null;
            resolve(confirmed);
        }
    }

    function showActionModal(title, message, confirmLabel) {
        return new Promise(resolve => {
            resolveActionConfirmation = resolve;
            if (actionTitle) actionTitle.textContent = title;
            if (actionMessage) actionMessage.textContent = message;
            if (confirmActionButton) confirmActionButton.textContent = confirmLabel;
            actionModal?.classList.remove('hidden');
            cancelActionButton?.focus();
        });
    }

    cancelActionButton?.addEventListener('click', () => closeActionModal(false));
    confirmActionButton?.addEventListener('click', () => closeActionModal(true));
    actionModal?.addEventListener('click', event => {
        if (event.target === actionModal) closeActionModal(false);
    });

    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && actionModal && !actionModal.classList.contains('hidden')) {
            closeActionModal(false);
        }
    });

    requestList?.addEventListener('click', async (event) => {
        const hideButton = event.target.closest('.request-hide-btn');
        if (hideButton && !hideButton.disabled) {
            if (!(await showActionModal('Hide consultation request?', 'This hides the request from your list. The consultation record is preserved.', 'Hide Request'))) return;
            hideButton.disabled = true;
            const feedback = window.studentFeedback;
            feedback?.showLoading('Hiding consultation request...');
            try {
                const cookie = document.cookie.split('; ').find(value => value.startsWith('csrftoken='));
                const response = await fetch(hideButton.dataset.hideUrl, {method: 'POST', headers: {'X-CSRFToken': cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : ''}});
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to hide this request. Please try again.');
                hideButton.closest('.request-item').remove();
                requestList.querySelector('.empty-state')?.remove();
                if (!requestList.querySelector('.request-item')) requestList.appendChild(createEmptyState());
                applyFilter();
                feedback?.showToast('Consultation request hidden.');
            } catch (error) {
                feedback?.showToast(error.message, true);
                hideButton.disabled = false;
            } finally {
                feedback?.hideLoading();
            }
            return;
        }
        const cancelButton = event.target.closest('.request-cancellation-btn');
        if (cancelButton && !cancelButton.disabled) {
            if (!(await showActionModal('Cancel consultation request?', 'This past consultation request will be marked as cancelled. Any linked calendar appointment will also be removed.', 'Cancel Consultation'))) return;
            cancelButton.disabled = true;
            const feedback = window.studentFeedback;
            feedback?.showLoading('Cancelling consultation request...');
            try {
                const cookie = document.cookie.split('; ').find(value => value.startsWith('csrftoken='));
                const response = await fetch(cancelButton.dataset.cancelUrl, {method: 'POST', headers: {'X-CSRFToken': cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : ''}});
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to cancel this request. Please try again.');
                const item = cancelButton.closest('.request-item');
                item.dataset.status = 'cancelled';
                const badge = item.querySelector('.status-badge');
                badge.className = 'status-badge status-cancelled';
                badge.textContent = 'Cancelled';
                cancelButton.remove();
                applyFilter();
                feedback?.showToast('Consultation request cancelled.');
            } catch (error) {
                feedback?.showToast(error.message, true);
                cancelButton.disabled = false;
            } finally {
                feedback?.hideLoading();
            }
            return;
        }
    });

    function renderPagination(pageCount) {
        if (!requestPagination) return;
        requestPagination.replaceChildren();
        const totalPages = Math.max(1, pageCount);

        const addNavigationButton = (label, page, ariaLabel) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'request-page-button request-page-navigation';
            button.textContent = label;
            button.setAttribute('aria-label', ariaLabel);
            button.disabled = page < 1 || page > totalPages || totalPages === 1;
            button.addEventListener('click', () => {
                currentPage = page;
                applyFilter();
                requestList?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
            requestPagination.appendChild(button);
        };

        addNavigationButton('<', currentPage - 1, 'Go to previous consultation request page');
        for (let page = 1; page <= totalPages; page += 1) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `request-page-button${page === currentPage ? ' active' : ''}`;
            button.textContent = String(page);
            button.setAttribute('aria-label', `Go to consultation request page ${page}`);
            button.setAttribute('aria-current', page === currentPage ? 'page' : 'false');
            button.disabled = totalPages === 1;
            button.addEventListener('click', () => {
                currentPage = page;
                applyFilter();
                requestList?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
            requestPagination.appendChild(button);
        }
        addNavigationButton('>', currentPage + 1, 'Go to next consultation request page');
    }

    function applyFilter(resetPage = false) {
        if (resetPage) currentPage = 1;
        const filter = activeFilter;
        const requestItems = requestList?.querySelectorAll('.request-item') || [];
        const matchingItems = [];
        const counts = {all: requestItems.length, pending: 0, upcoming: 0, completed: 0, closed: 0};
        requestItems.forEach(item => {
            const status = item.dataset.status;
            const group = status === 'approved' && item.dataset.upcoming === 'true' ? 'upcoming'
                : ['pending', 'cancellation_requested'].includes(status) ? 'pending'
                    : status === 'completed' ? 'completed' : 'closed';
            counts[group] += 1;
            const visible = filter === 'all' || filterGroups[filter]?.includes(status) || group === filter;
            if (visible) matchingItems.push(item);
        });
        Object.entries(counts).forEach(([key, count]) => {
            document.querySelectorAll(`[data-summary-count="${key}"], [data-filter-count="${key}"]`).forEach(node => { node.textContent = String(count); });
        });
        filterButtons.forEach(button => {
            const selected = button.dataset.filter === filter;
            button.classList.toggle('active', selected);
            button.setAttribute('aria-pressed', String(selected));
        });
        const pageCount = Math.ceil(matchingItems.length / REQUESTS_PER_PAGE);
        currentPage = pageCount ? Math.min(currentPage, pageCount) : 1;
        const pageStart = (currentPage - 1) * REQUESTS_PER_PAGE;
        const pageItems = new Set(matchingItems.slice(pageStart, pageStart + REQUESTS_PER_PAGE));
        requestItems.forEach(item => {
            item.style.display = pageItems.has(item) ? 'flex' : 'none';
        });
        renderPagination(pageCount);
        requestList?.querySelector('.filtered-empty-state')?.remove();
        if (requestItems.length && matchingItems.length === 0 && requestList) {
            const emptyState = createEmptyState(`No ${filterNames[filter]} requests`);
            emptyState.classList.add('filtered-empty-state');
            requestList.appendChild(emptyState);
        }
        if (requestResultCount) {
            requestResultCount.textContent = `${matchingItems.length} request${matchingItems.length === 1 ? '' : 's'}`;
        }
    }

    filterButtons.forEach(button => button.addEventListener('click', () => {
        activeFilter = button.dataset.filter || 'all';
        applyFilter(true);
    }));

    async function removeFinishedRequests() {
        if (!requestList) return;
        try {
            const response = await fetch('/student/api/consultation-requests/', { cache: 'no-store' });
            const data = await response.json();
            if (!response.ok) return;

            // A faculty decision changes the badge and available actions, not just list membership.
            const updated = new Map((data.consultations || []).map(item => [item.request_id, item]));
            if ([...requestList.querySelectorAll('.request-item')].some(item =>
                updated.has(item.dataset.requestId)
                && (updated.get(item.dataset.requestId).status !== item.dataset.status
                    || (updated.get(item.dataset.requestId).google_meet_link || '') !== (item.dataset.meetLink || '')))) {
                window.location.reload();
                return;
            }

            const activeRequestIds = new Set(
                (data.consultations || []).map(consultation => consultation.request_id),
            );
            requestList.querySelectorAll('.request-item').forEach(item => {
                if (!activeRequestIds.has(item.dataset.requestId)) {
                    item.remove();
                }
            });

            if (!requestList.querySelector('.request-item')) {
                requestList.querySelector('.empty-state')?.remove();
                requestList.appendChild(createEmptyState('No consultation requests yet'));
            }
            applyFilter();
        } catch (error) {
            // Keep the current list visible if the refresh is temporarily unavailable.
        }
    }

    applyFilter(true);
    window.setInterval(removeFinishedRequests, 10000);
});

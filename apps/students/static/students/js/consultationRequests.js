document.addEventListener('DOMContentLoaded', () => {
    const statusFilter = document.getElementById('statusFilter');
    const requestList = document.querySelector('.consultation-request-list');
    const requestResultCount = document.getElementById('requestResultCount');
    const requestPagination = document.getElementById('requestPagination');
    const REQUESTS_PER_PAGE = 12;
    let currentPage = 1;
    const actionModal = document.getElementById('consultationActionModal');
    const actionTitle = document.getElementById('consultationActionTitle');
    const actionMessage = document.getElementById('consultationActionMessage');
    const cancelActionButton = document.getElementById('cancelConsultationAction');
    const confirmActionButton = document.getElementById('confirmConsultationAction');
    const selectAllConsultations = document.getElementById('selectAllConsultations');
    const bulkDeleteConsultations = document.getElementById('bulkDeleteConsultations');
    let resolveActionConfirmation;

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

    function selectedRequests() {
        return [...(requestList?.querySelectorAll('.request-select:checked') || [])]
            .map(input => input.closest('.request-item'))
            .filter(Boolean);
    }

    function updateBulkSelection() {
        const selectable = [...(requestList?.querySelectorAll('.request-select') || [])];
        const selected = selectedRequests();
        if (bulkDeleteConsultations) {
            bulkDeleteConsultations.disabled = selected.length === 0;
            bulkDeleteConsultations.textContent = selected.length
                ? `Delete selected (${selected.length})`
                : 'Delete selected';
        }
        if (selectAllConsultations) {
            selectAllConsultations.checked = selectable.length > 0 && selected.length === selectable.length;
            selectAllConsultations.indeterminate = selected.length > 0 && selected.length < selectable.length;
            selectAllConsultations.disabled = selectable.length === 0;
        }
    }

    requestList?.addEventListener('change', event => {
        if (event.target.matches('.request-select')) updateBulkSelection();
    });
    selectAllConsultations?.addEventListener('change', () => {
        requestList?.querySelectorAll('.request-select').forEach(input => {
            input.checked = selectAllConsultations.checked;
        });
        updateBulkSelection();
    });

    bulkDeleteConsultations?.addEventListener('click', async () => {
        const items = selectedRequests();
        if (!items.length || !(await showActionModal(
            'Delete selected consultations?',
            `You are about to permanently delete ${items.length} consultation request${items.length === 1 ? '' : 's'}. Any linked calendar appointments will also be removed. This cannot be undone.`,
            'Delete Selected',
        ))) return;
        bulkDeleteConsultations.disabled = true;
        const feedback = window.studentFeedback;
        feedback?.showLoading('Deleting selected consultations...');
        try {
            const cookie = document.cookie.split('; ').find(value => value.startsWith('csrftoken='));
            const response = await fetch('/student/api/consultation-requests/bulk-delete/', {
                method: 'POST',
                headers: {
                    'X-CSRFToken': cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : '',
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ request_ids: items.map(item => item.dataset.requestId) }),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(data.error || 'Unable to delete the selected requests.');
            items.forEach(item => item.remove());
            if (!requestList.querySelector('.request-item') && !requestList.querySelector('.empty-state')) {
                const empty = document.createElement('li');
                empty.className = 'empty-state';
                empty.textContent = 'You have no active consultation requests.';
                requestList.appendChild(empty);
            }
            updateBulkSelection();
            applyFilter();
            feedback?.showToast(`${data.deleted || items.length} consultation request${(data.deleted || items.length) === 1 ? '' : 's'} deleted.`);
        } catch (error) {
            updateBulkSelection();
            feedback?.showToast(error.message, true);
        } finally {
            feedback?.hideLoading();
        }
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
                if (!requestList.querySelector('.request-item') && !requestList.querySelector('.empty-state')) {
                    const empty = document.createElement('li');
                    empty.className = 'empty-state';
                    empty.textContent = 'You have no visible consultation requests.';
                    requestList.appendChild(empty);
                }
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
                const status = item.querySelector('.request-status');
                const select = document.createElement('label');
                select.className = 'request-select-label';
                select.innerHTML = `<input type="checkbox" class="request-select" aria-label="Select cancelled consultation for deletion">`;
                const deleteButton = document.createElement('button');
                deleteButton.type = 'button';
                deleteButton.className = 'delete-request-btn';
                deleteButton.setAttribute('aria-label', 'Delete cancelled consultation request');
                deleteButton.title = 'Delete request';
                deleteButton.dataset.deleteUrl = cancelButton.dataset.deleteUrl;
                deleteButton.textContent = 'Delete';
                status.insertBefore(select, badge);
                status.appendChild(deleteButton);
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
        const button = event.target.closest('.delete-request-btn');
        if (!button || button.disabled) return;
        if (!(await showActionModal(
            'Delete consultation request?',
            'This consultation request will be permanently deleted. Any linked calendar appointment will also be removed.',
            'Delete Request',
        ))) return;
        button.disabled = true;
        const feedback = window.studentFeedback;
        feedback?.showLoading('Deleting consultation request...');
        try {
            const cookie = document.cookie.split('; ').find(value => value.startsWith('csrftoken='));
            const response = await fetch(button.dataset.deleteUrl, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : '' },
            });
            if (!response.ok) {
                const data = await response.json().catch(() => ({}));
                throw new Error(data.error || 'Unable to delete this request. Please try again.');
            }
            button.closest('.request-item').remove();
            if (!requestList.querySelector('.request-item') && !requestList.querySelector('.empty-state')) {
                const empty = document.createElement('li');
                empty.className = 'empty-state';
                empty.textContent = 'You have no active consultation requests.';
                requestList.appendChild(empty);
            }
            applyFilter();
            feedback?.showToast('Consultation request deleted.');
        } catch (error) {
            feedback?.showToast(error.message, true);
        } finally {
            button.disabled = false;
            feedback?.hideLoading();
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
        const filter = statusFilter?.value || 'all';
        const requestItems = requestList?.querySelectorAll('.request-item') || [];
        const matchingItems = [];
        requestItems.forEach(item => {
            const visible = filter === 'all' || item.dataset.status === filter;
            if (visible) matchingItems.push(item);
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
            const emptyState = document.createElement('li');
            emptyState.className = 'filtered-empty-state';
            emptyState.textContent = `No ${filter} consultation requests.`;
            requestList.appendChild(emptyState);
        }
        if (requestResultCount) {
            requestResultCount.textContent = `${matchingItems.length} request${matchingItems.length === 1 ? '' : 's'}`;
        }
        updateBulkSelection();
    }

    if (statusFilter) {
        statusFilter.addEventListener('change', () => applyFilter(true));
    }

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
                let emptyState = requestList.querySelector('.empty-state');
                if (!emptyState) {
                    emptyState = document.createElement('li');
                    emptyState.className = 'empty-state';
                    emptyState.textContent = 'You have no active consultation requests.';
                    requestList.appendChild(emptyState);
                }
            }
            applyFilter();
        } catch (error) {
            // Keep the current list visible if the refresh is temporarily unavailable.
        }
    }

    applyFilter(true);
    window.setInterval(removeFinishedRequests, 10000);
});

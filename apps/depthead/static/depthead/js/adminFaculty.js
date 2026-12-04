        const addFacultyBtn = document.getElementById('addFacultyBtn');
        const facultyModal = document.getElementById('facultyModal');
        const closeFacultyModal = document.getElementById('closeFacultyModal');
        const facultyForm = document.getElementById('facultyForm');
        const crudLoadingModal = document.getElementById('crudLoadingModal');
        const crudLoadingMessage = document.getElementById('crudLoadingMessage');
        const removeFacultyConfirmModal = document.getElementById('removeFacultyConfirmModal');
        const removeFacultyName = document.getElementById('removeFacultyName');
        const closeRemoveFacultyConfirm = document.getElementById('closeRemoveFacultyConfirm');
        const confirmRemoveFaculty = document.getElementById('confirmRemoveFaculty');
        const scheduleTemplateModal = document.getElementById('scheduleTemplateModal');
        const openScheduleTemplateModal = document.getElementById('openScheduleTemplateModal');
        const closeScheduleTemplateModal = document.getElementById('closeScheduleTemplateModal');
        const resetScheduleTemplate = document.getElementById('resetScheduleTemplate');
        const scheduleTemplateFields = document.getElementById('scheduleTemplateFields');
        const scheduleTemplateColumns = document.getElementById('scheduleTemplateColumns');
        const addScheduleTemplateAttribute = document.getElementById('addScheduleTemplateAttribute');
        const scheduleTemplateForm = scheduleTemplateModal?.querySelector('form');
        const scheduleTemplateUnsaved = document.getElementById('scheduleTemplateUnsaved');
        const initialTemplateColumns = JSON.stringify(readScheduleTemplateColumns());
        const requiredTemplateAttributes = new Set([
            'OFFERING_ID', 'SUBJ_CODE', 'SUBJECT_TITLE',
            'RECURRING_DAY', 'DAYFROM', 'DAYTO', 'TIMEFROM', 'TIMETO', 'ROOM',
        ]);
        let pendingRemoveForm = null;

        function askScheduleUploadConfirmation(changes) {
            return new Promise((resolve) => {
                const overlay = document.createElement('div');
                overlay.className = 'modal-overlay schedule-upload-confirm-overlay';
                overlay.setAttribute('role', 'dialog');
                overlay.setAttribute('aria-modal', 'true');
                overlay.setAttribute('aria-labelledby', 'scheduleUploadConfirmTitle');
                overlay.innerHTML = `
                  <div class="modal-content schedule-upload-confirm-modal">
                    <h2 id="scheduleUploadConfirmTitle">Review schedule changes</h2>
                    <p>This CSV will change the uploaded schedule in FacSync only. Admin uploads are not sent to Google Calendar. Existing manual and Google Calendar entries will be protected.</p>
                    <div class="schedule-upload-change-summary">
                      <span><strong>${changes.added?.length || 0}</strong> Added</span>
                      <span><strong>${changes.updated?.length || 0}</strong> Updated</span>
                      <span><strong>${changes.removed?.length || 0}</strong> Missing — kept</span>
                    </div>
                    <div class="schedule-upload-confirm-actions">
                      <button type="button" class="secondary-button" data-upload-cancel>Cancel</button>
                      <button type="button" class="primary-button" data-upload-confirm>Continue</button>
                    </div>
                  </div>`;
                const finish = (confirmed) => {
                    overlay.remove();
                    resolve(confirmed);
                };
                overlay.addEventListener('click', (event) => {
                    if (event.target === overlay || event.target.closest('[data-upload-cancel]')) finish(false);
                    if (event.target.closest('[data-upload-confirm]')) finish(true);
                });
                window.renderScheduleUploadDetails(overlay, changes);
                document.body.appendChild(overlay);
                overlay.querySelector('[data-upload-cancel]')?.focus();
            });
        }

        function askSimpleScheduleConfirmation(title, message, confirmLabel = 'Continue') {
            return new Promise((resolve) => {
                const overlay = document.createElement('div');
                overlay.className = 'modal-overlay schedule-upload-confirm-overlay';
                overlay.setAttribute('role', 'dialog');
                overlay.setAttribute('aria-modal', 'true');
                overlay.innerHTML = `
                  <div class="modal-content schedule-upload-confirm-modal">
                    <h2>${title}</h2>
                    <p>${message}</p>
                    <div class="schedule-upload-confirm-actions">
                      <button type="button" class="secondary-button" data-simple-cancel>Cancel</button>
                      <button type="button" class="primary-button" data-simple-confirm>${confirmLabel}</button>
                    </div>
                  </div>`;
                const finish = (confirmed) => {
                    overlay.remove();
                    resolve(confirmed);
                };
                overlay.addEventListener('click', (event) => {
                    if (event.target === overlay || event.target.closest('[data-simple-cancel]')) finish(false);
                    if (event.target.closest('[data-simple-confirm]')) finish(true);
                });
                document.body.appendChild(overlay);
                overlay.querySelector('[data-simple-cancel]')?.focus();
            });
        }

        document.querySelectorAll('#serverMessages [data-level]').forEach((message) => {
            showCrudToast(message.textContent.trim(), message.dataset.level.includes('error'));
        });

        function closeScheduleTemplateModalFn() {
            hideTemplateTooltip();
            if (scheduleTemplateModal) scheduleTemplateModal.classList.add('hidden');
        }

        if (openScheduleTemplateModal) {
            openScheduleTemplateModal.addEventListener('click', () => {
                scheduleTemplateModal.classList.remove('hidden');
            });
        }
        if (closeScheduleTemplateModal) closeScheduleTemplateModal.addEventListener('click', closeScheduleTemplateModalFn);
        if (resetScheduleTemplate) {
            resetScheduleTemplate.addEventListener('click', () => {
                const defaults = [
                    ['OFFERING_ID', 'OFFERING_ID'], ['SUBJ_CODE', 'SUBJ_CODE'],
                    ['SECTION', 'SECTION'], ['SUBJECT_TITLE', 'SUBJECT_TITLE'],
                    ['UNITS', 'UNITS'], ['LAB', 'LAB'], ['LECTURE', 'LECTURE'],
                    ['RECURRING_DAY', 'RECURRING_DAY'], ['DAYFROM', 'DAYFROM'],
                    ['DAYTO', 'DAYTO'], ['TIMEFROM', 'TIMEFROM'], ['TIMETO', 'TIMETO'],
                    ['ROOM', 'ROOM'],
                ];
                scheduleTemplateFields.innerHTML = '';
                defaults.forEach(([key, label]) => addTemplateAttributeRow(key, label));
                syncScheduleTemplateColumns();
            });
        }

        function addTemplateAttributeRow(key, label) {
            if (scheduleTemplateFields.querySelectorAll('.schedule-template-attribute').length >= 13) return;
            const row = document.createElement('div');
            row.className = 'modal-form-group schedule-template-attribute';
            row.dataset.key = key;
            row.innerHTML = `<label><span class="schedule-template-attribute-label">${label}</span><span class="schedule-template-field-key">${key}</span></label><div class="schedule-template-input-row"><input type="text" class="schedule-template-attribute-input" value="${label}" maxlength="20" required><span class="schedule-template-control-hint"><button type="button" class="schedule-template-remove">Remove</button></span></div>`;
            if (!key.startsWith('CUSTOM_')) {
                row.querySelector('.schedule-template-control-hint').remove();
            }
            scheduleTemplateFields.appendChild(row);
            updateTemplateAttributeLimit();
            return row;
        }

        function setTemplateControlHint(button, reason) {
            const wrapper = button.closest('.schedule-template-control-hint');
            if (!wrapper) return;
            if (reason) {
                wrapper.dataset.tooltip = reason;
                wrapper.setAttribute('aria-label', reason);
                wrapper.tabIndex = 0;
            } else {
                wrapper.removeAttribute('data-tooltip');
                wrapper.removeAttribute('aria-label');
                wrapper.removeAttribute('tabindex');
            }
        }

        function updateTemplateAttributeLimit() {
            if (!scheduleTemplateFields || !addScheduleTemplateAttribute) return;
            const count = scheduleTemplateFields.querySelectorAll('.schedule-template-attribute').length;
            addScheduleTemplateAttribute.disabled = count >= 13;
            addScheduleTemplateAttribute.textContent = count >= 13 ? 'Maximum 13 attributes' : '+ Add attribute';
            const lockReason = addScheduleTemplateAttribute.closest('fieldset')?.dataset.lockReason;
            setTemplateControlHint(addScheduleTemplateAttribute, lockReason || (count >= 13
                ? 'Maximum 13 attributes. Only added custom attributes can be removed.' : ''));
        }

        updateTemplateAttributeLimit();

        // Use one immediately visible tooltip outside the scrolling modal so it
        // remains readable over disabled controls and near the viewport edges.
        const templateTooltip = document.createElement('div');
        templateTooltip.id = 'scheduleTemplateTooltip';
        templateTooltip.className = 'schedule-template-tooltip';
        templateTooltip.setAttribute('role', 'tooltip');
        templateTooltip.hidden = true;
        document.body.appendChild(templateTooltip);
        let templateTooltipTarget = null;

        function hideTemplateTooltip() {
            templateTooltip.hidden = true;
            templateTooltipTarget?.removeAttribute('aria-describedby');
            templateTooltipTarget = null;
        }

        function showTemplateTooltip(event) {
            const target = event.target.closest('[data-tooltip]');
            if (!target || !scheduleTemplateModal.contains(target)) return;
            hideTemplateTooltip();
            templateTooltipTarget = target;
            templateTooltip.textContent = target.dataset.tooltip;
            target.setAttribute('aria-describedby', templateTooltip.id);
            templateTooltip.hidden = false;
            const bounds = target.getBoundingClientRect();
            const tooltipBounds = templateTooltip.getBoundingClientRect();
            const left = Math.max(12, Math.min(bounds.left, window.innerWidth - tooltipBounds.width - 12));
            const top = bounds.top >= tooltipBounds.height + 20
                ? bounds.top - tooltipBounds.height - 8
                : Math.min(bounds.bottom + 8, window.innerHeight - tooltipBounds.height - 12);
            templateTooltip.style.left = `${left}px`;
            templateTooltip.style.top = `${Math.max(12, top)}px`;
        }

        scheduleTemplateModal?.addEventListener('mouseover', showTemplateTooltip);
        scheduleTemplateModal?.addEventListener('focusin', showTemplateTooltip);
        for (const eventName of ['mouseout', 'focusout']) {
            scheduleTemplateModal?.addEventListener(eventName, (event) => {
                if (!templateTooltipTarget?.contains(event.relatedTarget)) hideTemplateTooltip();
            });
        }
        scheduleTemplateModal?.addEventListener('scroll', () => {
            if (templateTooltipTarget) showTemplateTooltip({target: templateTooltipTarget});
        }, true);
        window.addEventListener('resize', hideTemplateTooltip);
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') hideTemplateTooltip();
        });

        function readScheduleTemplateColumns() {
            return [...(scheduleTemplateFields?.querySelectorAll('.schedule-template-attribute') || [])]
                .map(row => ({key: row.dataset.key,
                    label: row.querySelector('.schedule-template-attribute-input')?.value.trim() || ''}));
        }

        function syncScheduleTemplateColumns() {
            updateTemplateAttributeLimit();
            if (!scheduleTemplateFields || !scheduleTemplateColumns) return;
            const columns = readScheduleTemplateColumns();
            scheduleTemplateColumns.value = JSON.stringify(columns);
            if (scheduleTemplateUnsaved) scheduleTemplateUnsaved.hidden = scheduleTemplateColumns.value === initialTemplateColumns;
        }

        function removeScheduleTemplateAttribute(row) {
            if (requiredTemplateAttributes.has(row.dataset.key)) {
                showCrudToast('Required schedule attributes cannot be deleted.', true);
                return;
            }
            row.remove();
            syncScheduleTemplateColumns();
        }

        scheduleTemplateFields?.addEventListener('click', (event) => {
            const button = event.target.closest('.schedule-template-remove');
            if (button && !button.matches(':disabled')) removeScheduleTemplateAttribute(button.closest('.schedule-template-attribute'));
        });
        scheduleTemplateFields?.addEventListener('input', (event) => {
            if (!event.target.classList.contains('schedule-template-attribute-input')) return;
            const label = event.target.closest('.schedule-template-attribute')?.querySelector('.schedule-template-attribute-label');
            if (label) label.textContent = event.target.value || 'Unnamed attribute';
            syncScheduleTemplateColumns();
        });

        addScheduleTemplateAttribute?.addEventListener('click', () => {
            if (scheduleTemplateFields.querySelectorAll('.schedule-template-attribute').length >= 13) {
                showCrudToast('Maximum 13 attributes. Remove an optional attribute before adding another.', true);
                return;
            }
            const used = new Set([...scheduleTemplateFields.querySelectorAll('.schedule-template-attribute')]
                .map((row) => row.dataset.key));
            let index = 1;
            let key = `CUSTOM_ATTRIBUTE_${index}`;
            while (used.has(key)) key = `CUSTOM_ATTRIBUTE_${++index}`;
            addTemplateAttributeRow(key, 'New attribute');
            syncScheduleTemplateColumns();
            scheduleTemplateFields.lastElementChild.querySelector('input').focus();
        });

        scheduleTemplateForm?.addEventListener('submit', (event) => {
            if (scheduleTemplateFields.querySelectorAll('.schedule-template-attribute').length > 13) {
                event.preventDefault();
                showCrudToast('Maximum 13 attributes. Remove optional attributes before saving.', true);
                return;
            }
            syncScheduleTemplateColumns();
            const submitButton = scheduleTemplateForm.querySelector('button[type="submit"]');
            if (submitButton) submitButton.disabled = true;
            setCrudLoading(true, 'Saving schedule template...');
        });
        if (scheduleTemplateModal) {
            scheduleTemplateModal.addEventListener('click', (event) => {
                if (event.target === scheduleTemplateModal) closeScheduleTemplateModalFn();
            });
        }

        function setCrudLoading(isLoading, message = 'Processing request...') {
            if (!crudLoadingModal) return;
            if (crudLoadingMessage) crudLoadingMessage.textContent = message;
            crudLoadingModal.classList.toggle('show', isLoading);
            document.body.setAttribute('aria-busy', isLoading ? 'true' : 'false');
        }

        function closeRemoveFacultyConfirmation() {
            if (removeFacultyConfirmModal) removeFacultyConfirmModal.classList.add('hidden');
            pendingRemoveForm = null;
        }

        function openFacultyModal() {
            facultyModal.classList.remove('hidden');
        }

        function closeFacultyModalFn() {
            facultyModal.classList.add('hidden');
            facultyForm.reset();
        }

        addFacultyBtn.addEventListener('click', openFacultyModal);
        closeFacultyModal.addEventListener('click', closeFacultyModalFn);
        facultyModal.addEventListener('click', (event) => {
            if (event.target === facultyModal) {
                closeFacultyModalFn();
            }
        });

        facultyForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const submitButton = facultyForm.querySelector('button[type="submit"]');
            if (submitButton) submitButton.disabled = true;
            setCrudLoading(true, 'Sending faculty invitation...');

            try {
                const response = await fetch(facultyForm.action, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Accept': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest',
                        'X-CSRFToken': getCsrfToken(),
                    },
                    body: new FormData(facultyForm),
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok || !data.success) {
                    throw new Error(data.error || 'Unable to create the faculty invitation.');
                }

                closeFacultyModalFn();
                showCrudToast(data.message || (data.existing_account
                    ? 'Faculty access added.'
                    : 'Faculty invitation created.'));
                if (data.email_sent === false) showEmailFailureNote();
                window.setTimeout(() => window.location.reload(), data.email_sent === false ? 3000 : 1100);
            } catch (error) {
                setCrudLoading(false);
                showCrudToast(error.message || 'Unable to add or invite the faculty account.', true);
                if (submitButton) submitButton.disabled = false;
            }
        });

        document.querySelectorAll('.remove-faculty-trigger').forEach((button) => {
            button.addEventListener('click', (event) => {
                event.preventDefault();
                pendingRemoveForm = button.closest('.remove-faculty-form');
                const facultyAccess = button.dataset.accessAction?.endsWith('-faculty');
                const activating = button.dataset.accessAction === 'reactivate' || button.dataset.accessAction === 'reactivate-faculty';
                const deleting = button.dataset.accessAction === 'delete';
                document.getElementById('removeFacultyConfirmTitle').textContent = facultyAccess
                    ? `${activating ? 'Reactivate' : 'Deactivate'} Faculty Access`
                    : deleting ? 'Permanently Remove Faculty' : activating ? 'Reactivate Faculty' : 'Deactivate Faculty';
                document.getElementById('facultyAccessWarning').textContent = facultyAccess
                    ? `${activating ? 'Restore' : 'Deactivate'} Faculty access for `
                    : deleting ? 'Permanently remove the account for ' : activating ? 'Restore access for ' : `${button.dataset.historyCount} consultation record(s) will be preserved. Login and new booking access will be removed. Pending and approved appointments will keep their current status. Deactivate `;
                document.getElementById('facultyRemovalWarning').textContent = facultyAccess
                    ? 'The Admin account and login remain active. The Faculty profile, schedules, and consultation history are preserved.'
                    : deleting
                    ? 'This cannot be undone. The account and associated schedules and queue entries will be deleted. Accounts with consultation history or other roles cannot be removed here.'
                    : 'Consultation history and schedules are preserved. Access can be restored by an authorized administrator.';
                confirmRemoveFaculty.textContent = deleting ? 'Remove permanently' : 'Confirm';
                if (removeFacultyName) {
                    removeFacultyName.textContent = button.dataset.facultyName || 'this faculty member';
                }
                if (removeFacultyConfirmModal) removeFacultyConfirmModal.classList.remove('hidden');
            });
        });

        if (closeRemoveFacultyConfirm) closeRemoveFacultyConfirm.addEventListener('click', closeRemoveFacultyConfirmation);
        if (removeFacultyConfirmModal) {
            removeFacultyConfirmModal.addEventListener('click', (event) => {
                if (event.target === removeFacultyConfirmModal) closeRemoveFacultyConfirmation();
            });
        }
        if (confirmRemoveFaculty) {
            confirmRemoveFaculty.addEventListener('click', () => {
                if (!pendingRemoveForm) return;
                const form = pendingRemoveForm;
                closeRemoveFacultyConfirmation();
                form.requestSubmit();
            });
        }

const scheduleFileInput = document.getElementById('facultyScheduleFile');
const schedulePreviewModal = document.getElementById('facultySchedulePreviewModal');
const schedulePreviewClose = document.getElementById('closeFacultySchedulePreview');
const schedulePreviewFaculty = document.getElementById('facultySchedulePreviewFaculty');
const scheduleUploadStatus = document.getElementById('facultyScheduleUploadStatus');
const schedulePreviewEmpty = document.getElementById('facultySchedulePreviewEmpty');
const schedulePreviewTable = document.getElementById('facultySchedulePreviewTable');
const schedulePreviewHead = document.getElementById('facultySchedulePreviewHead');
const schedulePreviewBody = document.getElementById('facultySchedulePreviewBody');
const schedulePreviewSearch = document.getElementById('facultySchedulePreviewSearch');
const schedulePreviewCount = document.getElementById('facultySchedulePreviewCount');
const deleteUploadedScheduleButton = document.getElementById('deleteFacultyUploadedSchedule');
let schedulePreviewRows = [];
let schedulePreviewColumns = [];
let selectedFacultyId = '';
let selectedFacultyUploadUrl = '';
let selectedFacultyPreviewUrl = '';
let selectedFacultyDeleteUrl = '';

function getCsrfToken() {
    const pageToken = document.querySelector('#deptheadCsrfToken input[name="csrfmiddlewaretoken"]');
    if (pageToken && pageToken.value) return pageToken.value;
    const cookie = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='));
    return cookie ? decodeURIComponent(cookie.split('=')[1]) : '';
}

function showCrudToast(message, isError = false, duration = 3200) {
    const existing = document.querySelector('.toast');
    if (existing) existing.remove();
    const toast = document.createElement('div');
    toast.className = `toast${isError ? ' error' : ''}`;
    toast.setAttribute('role', isError ? 'alert' : 'status');
    toast.setAttribute('aria-live', isError ? 'assertive' : 'polite');
    toast.innerHTML = `<div class="toast-content"><span class="toast-label">${isError ? 'Error' : 'Notice'}</span><span class="toast-message"></span></div><button type="button" class="toast-close" aria-label="Dismiss notification">&times;</button>`;
    toast.querySelector('.toast-message').textContent = message;
    toast.querySelector('.toast-close').addEventListener('click', () => toast.remove());
    (document.querySelector('dialog[open]') || document.body).appendChild(toast);
    requestAnimationFrame(() => toast.classList.add('show'));
    window.setTimeout(() => {
        toast.classList.remove('show');
        window.setTimeout(() => toast.remove(), 250);
    }, isError ? 15000 : duration);
}

function showEmailFailureNote() {
    const toast = document.querySelector('.toast:not(.error)');
    if (!toast) return;

    const note = document.createElement('small');
    note.className = 'email-failure-note';
    note.textContent = 'Note: confirmation email could not be sent.';
    toast.appendChild(note);
}

document.querySelectorAll('.crud-action-form').forEach((form) => {
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (form.dataset.processing === 'true') return;
        form.dataset.processing = 'true';

        const submitButton = form.querySelector('button[type="submit"]');
        const formToken = form.querySelector('[name="csrfmiddlewaretoken"]');
        if (submitButton) submitButton.disabled = true;
        setCrudLoading(true, 'Updating faculty account...');

        try {
            const response = await fetch(form.getAttribute('action'), {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Accept': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-CSRFToken': formToken ? formToken.value : getCsrfToken(),
                },
                body: new FormData(form),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.success) {
                throw new Error(data.error || 'Unable to complete the request.');
            }

            showCrudToast(data.message || 'Request completed successfully.');
            const emailFailed = data.email_sent === false;
            if (emailFailed) {
                showEmailFailureNote();
            }
            window.setTimeout(() => window.location.reload(), emailFailed ? 3000 : 1100);
        } catch (error) {
            setCrudLoading(false);
            showCrudToast(error.message || 'Unable to complete the request.', true);
            form.dataset.processing = 'false';
            if (submitButton) submitButton.disabled = false;
        }
    });
});

function setScheduleUploadStatus(message, isError = false) {
    if (!scheduleUploadStatus) return;
    scheduleUploadStatus.textContent = message;
    scheduleUploadStatus.className = `calendar-sync-status${isError ? ' error' : ''}`;
}

function closeSchedulePreview() {
    if (schedulePreviewModal) schedulePreviewModal.classList.add('hidden');
}

function renderSchedulePreview(rows) {
    if (!schedulePreviewBody || !schedulePreviewTable || !schedulePreviewEmpty || !schedulePreviewHead) return;
    schedulePreviewHead.innerHTML = '';
    schedulePreviewColumns.forEach((column) => {
        const th = document.createElement('th');
        th.textContent = column.label;
        schedulePreviewHead.appendChild(th);
    });
    const uploaderHeader = document.createElement('th');
    uploaderHeader.textContent = 'Uploader';
    schedulePreviewHead.appendChild(uploaderHeader);
    schedulePreviewBody.innerHTML = '';
    rows.forEach((row) => {
        const tr = document.createElement('tr');
        schedulePreviewColumns.map((column) => row[column.key] || '').concat(
            row.uploader_label || 'Uploader unknown',
        ).forEach((value) => {
            const td = document.createElement('td');
            td.textContent = value;
            tr.appendChild(td);
        });
        schedulePreviewBody.appendChild(tr);
    });
    schedulePreviewEmpty.classList.toggle('hidden', rows.length > 0);
    schedulePreviewTable.classList.toggle('hidden', rows.length === 0);
    if (schedulePreviewCount) schedulePreviewCount.textContent = `${rows.length} row${rows.length === 1 ? '' : 's'}`;
    if (deleteUploadedScheduleButton) deleteUploadedScheduleButton.disabled = rows.length === 0;
}

schedulePreviewSearch?.addEventListener('input', () => {
    const query = schedulePreviewSearch.value.trim().toLowerCase();
    renderSchedulePreview(schedulePreviewRows.filter((row) => Object.values(row)
        .some((value) => String(value ?? '').toLowerCase().includes(query))));
});

function selectFacultySchedule(button) {
    selectedFacultyId = button.dataset.facultyId || '';
    selectedFacultyUploadUrl = button.dataset.uploadUrl || '';
    selectedFacultyPreviewUrl = button.dataset.previewUrl || '';
    selectedFacultyDeleteUrl = button.dataset.deleteUrl || '';
    if (schedulePreviewFaculty) {
        schedulePreviewFaculty.textContent = `Uploaded schedule for ${button.dataset.facultyName || 'selected faculty'}`;
    }
}

async function viewFacultySchedulePreview(button) {
    selectFacultySchedule(button);
    if (schedulePreviewModal) schedulePreviewModal.classList.remove('hidden');
    renderSchedulePreview([]);
    schedulePreviewRows = [];
    setScheduleUploadStatus('Loading uploaded schedule...');
    setCrudLoading(true, 'Loading uploaded schedule...');
    try {
        const response = await fetch(selectedFacultyPreviewUrl, {
            credentials: 'same-origin',
            headers: { 'Accept': 'application/json' },
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || 'Unable to load the uploaded schedule.');
        schedulePreviewColumns = data.template_columns || [];
        schedulePreviewRows = data.preview || [];
        if (schedulePreviewSearch) schedulePreviewSearch.value = '';
        renderSchedulePreview(schedulePreviewRows);
        setScheduleUploadStatus(
            data.preview && data.preview.length
                ? `${data.preview.length} uploaded schedule row(s).`
                : 'No uploaded schedule found for this faculty member.',
        );
    } catch (error) {
        setScheduleUploadStatus(error.message, true);
    } finally {
        setCrudLoading(false);
    }
}

document.querySelectorAll('.upload-faculty-schedule-btn').forEach((button) => {
    button.addEventListener('click', () => {
        selectFacultySchedule(button);
        if (schedulePreviewFaculty) {
            schedulePreviewFaculty.textContent = `Upload schedule for ${button.dataset.facultyName || 'selected faculty'}`;
        }
        renderSchedulePreview([]);
        setScheduleUploadStatus('');
        if (scheduleFileInput) {
            scheduleFileInput.value = '';
            scheduleFileInput.click();
        }
    });
});

document.querySelectorAll('.view-faculty-schedule-preview-btn').forEach((button) => {
    button.addEventListener('click', () => viewFacultySchedulePreview(button));
});

if (deleteUploadedScheduleButton) {
    deleteUploadedScheduleButton.addEventListener('click', async () => {
        if (!selectedFacultyDeleteUrl || deleteUploadedScheduleButton.disabled) return;
        if (!(await askSimpleScheduleConfirmation(
            'Delete uploaded schedule?',
            'This will delete the uploaded schedule for this faculty member. Consultation events will not be removed.',
            'Delete schedule',
        ))) return;

        deleteUploadedScheduleButton.disabled = true;
        setCrudLoading(true, 'Deleting uploaded schedule...');
        try {
            const response = await fetch(selectedFacultyDeleteUrl, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Accept': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-CSRFToken': getCsrfToken(),
                },
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.success) {
                throw new Error(data.error || 'Unable to delete the uploaded schedule.');
            }
            renderSchedulePreview([]);
            setScheduleUploadStatus(data.message || 'Uploaded schedule deleted.');
            showCrudToast(data.message || 'Uploaded schedule deleted.');
        } catch (error) {
            showCrudToast(error.message || 'Unable to delete the uploaded schedule.', true);
            deleteUploadedScheduleButton.disabled = false;
        } finally {
            setCrudLoading(false);
        }
    });
}

if (schedulePreviewClose) schedulePreviewClose.addEventListener('click', closeSchedulePreview);
if (schedulePreviewModal) {
    schedulePreviewModal.addEventListener('click', (event) => {
        if (event.target === schedulePreviewModal) closeSchedulePreview();
    });
}

if (scheduleFileInput) {
    scheduleFileInput.addEventListener('change', async () => {
        const file = scheduleFileInput.files[0];
        if (!file || !selectedFacultyId || !selectedFacultyUploadUrl) {
            setScheduleUploadStatus('Unable to identify the selected faculty member.', true);
            return;
        }
        if (!file.name.toLowerCase().endsWith('.csv')) {
            showCrudToast('Please choose a .csv file.', true);
            return;
        }
        // Keep the results dialog closed while the upload decisions are pending.
        if (schedulePreviewModal) schedulePreviewModal.classList.add('hidden');
        const formData = new FormData();
        formData.append('file', file);
        setScheduleUploadStatus('Validating and saving schedule...');
        setCrudLoading(true, 'Uploading faculty schedule...');
        try {
            let data;
            let confirmed = false;
            while (true) {
                const response = await fetch(selectedFacultyUploadUrl, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() },
                    body: formData,
                });
                data = await response.json().catch(() => ({}));
                if (response.status === 409 && data.requires_confirmation && !confirmed) {
                    const changes = data.changes || {};
                    setCrudLoading(false);
                    const shouldContinue = await askScheduleUploadConfirmation(changes);
                    if (!shouldContinue) throw new Error('Schedule upload cancelled.');
                    setCrudLoading(true, 'Uploading faculty schedule...');
                    formData.append('confirm_upload', 'true');
                    formData.set('preview_token', data.preview_token);
                    confirmed = true;
                    continue;
                }
                if (!response.ok) {
                    const details = [data.error || 'Unable to upload schedule.', ...(data.errors || [])].join(' ');
                    throw new Error(details);
                }
                break;
            }
            schedulePreviewColumns = data.template_columns || schedulePreviewColumns;
            schedulePreviewRows = data.preview || [];
            if (schedulePreviewSearch) schedulePreviewSearch.value = '';
            renderSchedulePreview(schedulePreviewRows);
            if (schedulePreviewModal) schedulePreviewModal.classList.remove('hidden');
            setScheduleUploadStatus(
                [data.message || 'Schedule saved in FacSync only. It was not sent to Google Calendar.', ...(data.errors || [])].join(' '),
            );
        } catch (error) {
            setScheduleUploadStatus(error.message, true);
            showCrudToast(error.message, true);
        } finally {
            setCrudLoading(false);
            scheduleFileInput.value = '';
        }
    });
}

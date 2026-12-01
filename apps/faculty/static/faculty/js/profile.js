document.addEventListener('DOMContentLoaded', () => {
    const facultyFeedback = window.facultyFeedback;
    document.querySelectorAll('#profile-messages [data-message]').forEach((message) => {
        facultyFeedback?.showToast(message.dataset.message, message.dataset.level?.includes('error'));
    });

    // --- Profile API Helpers ---

    // Retrieve the CSRF token required by profile update requests.
    function getCsrfToken() {
        const cookie = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='));
        return cookie ? decodeURIComponent(cookie.split('=')[1]) : '';
    }

    // Save one editable faculty profile field to the server.
    async function saveProfileField(field, value) {
        facultyFeedback?.showLoading('Saving profile changes...');
        const body = new URLSearchParams({ field, value });
        try {
            const response = await fetch(window.location.pathname, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCsrfToken(),
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                body,
            });
            if (!response.ok) {
                throw new Error('Unable to save profile changes.');
            }
            return response.json();
        } finally {
            facultyFeedback?.hideLoading();
        }
    }

    // --- Office Location Editing ---

    // Register controls for viewing and updating the faculty office location.
    const officeLocationGroup = document.getElementById('office-location-group');
    if (officeLocationGroup) {
        const locationText = document.getElementById('office-location-text');
        const locationInput = document.getElementById('office-location-input');
        const editBtn = document.getElementById('edit-office-btn');
        const saveBtn = document.getElementById('save-office-btn');

        editBtn.addEventListener('click', () => {
            locationText.classList.add('hidden');
            editBtn.classList.add('hidden');

            locationInput.classList.remove('hidden');
            saveBtn.classList.remove('hidden');
            locationInput.focus();
        });

        saveBtn.addEventListener('click', async () => {
            try {
                const newLocation = locationInput.value.trim();
                await saveProfileField('office_location', newLocation);
                locationText.textContent = newLocation || 'Not assigned';
                locationText.classList.remove('hidden');
                editBtn.classList.remove('hidden');
                locationInput.classList.add('hidden');
                saveBtn.classList.add('hidden');
                facultyFeedback?.showToast('Office location saved successfully.');
            } catch (error) {
                facultyFeedback?.showToast(error.message, true);
            }
        });
    }

    // --- Consultation Note Editing ---
    const consultationNoteGroup = document.getElementById('consultation-note-group');
    if (consultationNoteGroup) {
        const noteText = document.getElementById('consultation-note-text');
        const noteInput = document.getElementById('consultation-note-input');
        const editBtn = document.getElementById('edit-consultation-note-btn');
        const saveBtn = document.getElementById('save-consultation-note-btn');

        editBtn.addEventListener('click', () => {
            noteText.classList.add('hidden');
            editBtn.classList.add('hidden');
            noteInput.classList.remove('hidden');
            saveBtn.classList.remove('hidden');
            noteInput.focus();
        });

        saveBtn.addEventListener('click', async () => {
            try {
                const consultationNote = noteInput.value.trim();
                await saveProfileField('consultation_note', consultationNote);
                noteText.textContent = consultationNote || 'Not provided';
                noteText.classList.remove('hidden');
                editBtn.classList.remove('hidden');
                noteInput.classList.add('hidden');
                saveBtn.classList.add('hidden');
                facultyFeedback?.showToast('Consultation note saved successfully.');
            } catch (error) {
                facultyFeedback?.showToast(error.message, true);
            }
        });
    }

    // --- Biography Editing ---

    // Register controls for viewing and updating the faculty biography.
    const biographyGroup = document.getElementById('biography-group');
    if (biographyGroup) {
        const bioText = document.getElementById('biography-text');
        const bioInput = document.getElementById('biography-input');
        const bioCount = document.getElementById('biography-count');
        const updateBioCount = () => {
            bioCount.textContent = `${bioInput.value.length} / ${bioInput.maxLength} characters`;
        };
        bioInput.addEventListener('input', updateBioCount);
        updateBioCount();
        const editBtn = document.getElementById('edit-bio-btn');
        const saveBtn = document.getElementById('save-bio-btn');

        editBtn.addEventListener('click', () => {
            bioText.classList.add('hidden');
            editBtn.classList.add('hidden');

            bioInput.classList.remove('hidden');
            bioCount.classList.remove('hidden');
            updateBioCount();
            saveBtn.classList.remove('hidden');
            bioInput.focus();
        });

        saveBtn.addEventListener('click', async () => {
            try {
                const biography = bioInput.value.trim();
                await saveProfileField('biography', biography);
                bioText.textContent = biography || 'No biography added yet.';
                bioText.classList.remove('hidden');
                editBtn.classList.remove('hidden');
                bioInput.classList.add('hidden');
                bioCount.classList.add('hidden');
                saveBtn.classList.add('hidden');
                facultyFeedback?.showToast('Biography saved successfully.');
            } catch (error) {
                facultyFeedback?.showToast(error.message, true);
            }
        });
    }

    // --- Google Calendar Integration ---
    const calendarStatus = document.getElementById('calendar-status');
    const connectBtn = document.getElementById('calendar-connect-btn');
    const disconnectBtn = document.getElementById('calendar-disconnect-btn');
    const syncToggle = document.getElementById('calendar-sync-toggle');
    const lastSync = document.getElementById('calendar-last-sync');
    const syncError = document.getElementById('calendar-sync-error');
    const calendarConfirmModal = document.getElementById('calendarConfirmModal');
    const closeCalendarConfirm = document.getElementById('closeCalendarConfirm');
    const confirmCalendarAction = document.getElementById('confirmCalendarAction');
    const calendarConfirmTitle = document.getElementById('calendarConfirmTitle');
    const calendarConfirmMessage = document.getElementById('calendarConfirmMessage');
    let calendarConfirmResolver = null;
    let calendarConfirmPreviousFocus = null;
    let calendarConnectPending = false;

    function closeCalendarConfirmModal(confirmed = false) {
        calendarConfirmModal?.classList.add('hidden');
        document.body.style.overflow = '';
        const resolver = calendarConfirmResolver;
        calendarConfirmResolver = null;
        calendarConfirmPreviousFocus?.focus();
        calendarConfirmPreviousFocus = null;
        resolver?.(confirmed);
    }

    function askCalendarConfirmation(action) {
        if (!calendarConfirmModal) return Promise.resolve(false);
        const connecting = action === 'connect';
        calendarConfirmTitle.textContent = connecting ? 'Connect Google Calendar?' : 'Disconnect Google Calendar?';
        calendarConfirmMessage.textContent = connecting
            ? 'FacSync will use your Google Calendar to synchronize schedule and consultation events.'
            : 'FacSync copies will be removed, but your Google Calendar events will remain in Google Calendar.';
        confirmCalendarAction.textContent = connecting ? 'Connect Calendar' : 'Disconnect Calendar';
        confirmCalendarAction.classList.toggle('btn-danger', !connecting);
        calendarConfirmPreviousFocus = document.activeElement;
        calendarConfirmModal.classList.remove('hidden');
        document.body.style.overflow = 'hidden';
        confirmCalendarAction.focus();
        return new Promise((resolve) => { calendarConfirmResolver = resolve; });
    }

    confirmCalendarAction?.addEventListener('click', () => closeCalendarConfirmModal(true));
    closeCalendarConfirm?.addEventListener('click', () => closeCalendarConfirmModal(false));
    calendarConfirmModal?.addEventListener('click', (event) => {
        if (event.target === calendarConfirmModal) closeCalendarConfirmModal(false);
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !calendarConfirmModal?.classList.contains('hidden')) {
            closeCalendarConfirmModal(false);
        }
    });

    // Update the calendar connection controls to match the current connection state.
    function setCalendarConnected(isConnected) {
        if (isConnected) {
            calendarStatus.textContent = 'Connected';
            calendarStatus.className = 'connection-status status-connected';
            connectBtn.classList.add('hidden');
            disconnectBtn.classList.remove('hidden');
        } else {
            calendarStatus.textContent = 'Not Connected';
            calendarStatus.className = 'connection-status status-disconnected';
            connectBtn.classList.remove('hidden');
            disconnectBtn.classList.add('hidden');
            if (syncToggle) {
                syncToggle.checked = false;
                syncToggle.disabled = true;
            }
        }
    }

    if (connectBtn && disconnectBtn && calendarStatus) {
        connectBtn.addEventListener('click', async () => {
            if (calendarConnectPending) return;
            calendarConnectPending = true;
            connectBtn.disabled = true;
            const confirmed = await askCalendarConfirmation('connect');
            if (!confirmed) {
                calendarConnectPending = false;
                connectBtn.disabled = false;
                return;
            }
            confirmCalendarAction.disabled = true;
            confirmCalendarAction.textContent = 'Connecting...';
            facultyFeedback?.showLoading('Connecting Google Calendar...');
            window.location.href = '/faculty/calendar/connect';
        });

        disconnectBtn.addEventListener('click', async () => {
            if (!await askCalendarConfirmation('disconnect')) return;
            facultyFeedback?.showLoading('Disconnecting Google Calendar...');
            try {
                const response = await fetch('/faculty/calendar/disconnect/', {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() },
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || 'Unable to disconnect Google Calendar.');
                setCalendarConnected(false);
                if (lastSync) lastSync.textContent = 'Not synced yet';
                facultyFeedback?.showToast('Google Calendar disconnected successfully.');
            } catch (error) {
                facultyFeedback?.showToast(error.message, true);
            } finally {
                facultyFeedback?.hideLoading();
            }
        });

        if (syncToggle) {
            syncToggle.addEventListener('change', async () => {
                const enabled = syncToggle.checked;
                syncToggle.disabled = true;
                if (syncError) {
                    syncError.textContent = '';
                    syncError.classList.add('hidden');
                }
                facultyFeedback?.showLoading('Updating calendar sync...');
                try {
                    const response = await fetch('/faculty/api/calendar/preference/', {
                        method: 'POST',
                        headers: {
                            'X-CSRFToken': getCsrfToken(),
                            'Content-Type': 'application/json',
                        },
                        body: JSON.stringify({ sync_enabled: enabled }),
                    });
                    const data = await response.json().catch(() => ({}));
                    if (!response.ok) throw new Error(data.error || 'Unable to update sync preference.');
                    if (data.last_synced_at && lastSync) {
                        lastSync.textContent = `Last synced ${new Date(data.last_synced_at).toLocaleString()}`;
                    }
                    if (data.error && syncError) {
                        syncError.textContent = data.error;
                        syncError.classList.remove('hidden');
                        facultyFeedback?.showToast(data.error, true);
                    } else {
                        facultyFeedback?.showToast('Calendar sync preference updated successfully.');
                    }
                } catch (error) {
                    syncToggle.checked = !enabled;
                    if (syncError) {
                        syncError.textContent = error.message;
                        syncError.classList.remove('hidden');
                    }
                    facultyFeedback?.showToast(error.message, true);
                } finally {
                    syncToggle.disabled = false;
                    facultyFeedback?.hideLoading();
                }
            });
        }

        const isConnected = !disconnectBtn.classList.contains('hidden');
        setCalendarConnected(isConnected);
        if (syncToggle) syncToggle.disabled = !isConnected;
    }
});

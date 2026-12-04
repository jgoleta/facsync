document.addEventListener("DOMContentLoaded", () => {
  const facultyFeedback = window.facultyFeedback;
  const calendarGrid = document.getElementById("calendarGrid");
  const legendList = document.getElementById("legendList");
  const dayLabels = document.querySelector(".day-labels");
  const viewControls = document.querySelector(".view-controls");
  const calendarSyncStatus = document.getElementById("calendar-sync-status");
  const syncCalendarBtn = document.getElementById("syncCalendarBtn");
  const monthSelect = document.getElementById("calendar-month-select");
  const yearSelect = document.getElementById("calendar-year-select");
  const walkInToggle = document.getElementById("walkInToggle");
  const walkInFeedback = document.getElementById("walkInFeedback");
  const uploadScheduleBtn = document.getElementById("upload-schedule-btn");
  const downloadScheduleTemplateBtn = document.getElementById("download-schedule-template-btn");
  const viewUploadPreviewBtn = document.getElementById("view-upload-preview-btn");
  const clearScheduleBtn = document.getElementById("clear-schedule-btn");
  const scheduleCsvInput = document.getElementById("schedule-csv-input");
  const scheduleUploadStatus = document.getElementById("schedule-upload-status");
  const schedulePreviewModal = document.getElementById("schedule-preview-modal");
  const schedulePreviewCard = document.getElementById("schedule-preview-card");
  const schedulePreviewClose = document.getElementById("schedule-preview-close");
  const schedulePreviewBody = document.getElementById("schedule-preview-body");
  const schedulePreviewHead = document.getElementById("schedule-preview-head");
  const schedulePreviewSearch = document.getElementById("schedule-preview-search");
  const schedulePreviewEmpty = document.getElementById("schedule-preview-empty");
  const schedulePreviewCount = document.getElementById("schedule-preview-count");

  downloadScheduleTemplateBtn?.addEventListener("click", () => {
    const downloadUrl = downloadScheduleTemplateBtn.dataset.downloadUrl;
    if (downloadUrl) window.location.assign(downloadUrl);
  });
  const bulkDeleteEventsBtn = document.getElementById("delete-selected-events-btn");
  const bulkDeleteEventsModal = document.getElementById("bulk-delete-events-modal");
  const bulkDeleteEventsClose = document.getElementById("bulk-delete-events-close");
  const bulkDeleteEventsCancel = document.getElementById("bulk-delete-events-cancel");
  const bulkDeleteEventsList = document.getElementById("bulk-delete-events-list");
  const bulkDeleteEventsEmpty = document.getElementById("bulk-delete-events-empty");
  const bulkDeleteEventsConfirm = document.getElementById("bulk-delete-events-confirm");
  const deleteEventConfirmModal = document.getElementById("deleteEventConfirmModal");
  const deleteEventConfirmMessage = document.getElementById("deleteEventConfirmMessage");
  const deleteEventConfirmClose = document.getElementById("deleteEventConfirmClose");
  const deleteEventConfirmCancel = document.getElementById("deleteEventConfirmCancel");
  const deleteEventConfirmYes = document.getElementById("deleteEventConfirmYes");
  const deleteEventConfirmAll = document.getElementById("deleteEventConfirmAll");
  const scheduleCrudLoadingOverlay = document.getElementById("facultyLoadingOverlay");
  const scheduleCrudLoadingMessage = document.getElementById("facultyLoadingMessage");
  let schedulePreviewEventIds = [];
  let bulkDeleteEventIds = new Set();
  let schedulePreviewHasOtherUploader = false;
  let schedulePreviewRows = [];
  let schedulePreviewColumns = [];
  let returnToSchedulePreview = false;
  let scheduleUploadInProgress = false;
  let scheduleCrudLoadingCount = 0;
  let deleteEventConfirmResolver = null;

  function askScheduleUploadConfirmation(changes) {
    return new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "modal-overlay schedule-upload-confirm-overlay";
      overlay.setAttribute("role", "dialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-labelledby", "scheduleUploadConfirmTitle");
      overlay.innerHTML = `
        <div class="modal-content schedule-upload-confirm-modal">
          <h2 id="scheduleUploadConfirmTitle">Review schedule changes</h2>
          <p>This CSV will change your uploaded schedule. Existing manual and Google Calendar entries will be protected.</p>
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
      overlay.addEventListener("click", (event) => {
        if (event.target === overlay || event.target.closest("[data-upload-cancel]")) finish(false);
        if (event.target.closest("[data-upload-confirm]")) finish(true);
      });
      window.renderScheduleUploadDetails(overlay, changes);
      document.body.appendChild(overlay);
      overlay.querySelector("[data-upload-cancel]")?.focus();
    });
  }

  function askDeleteConfirmation(message, recurring = false) {
    return new Promise((resolve) => {
      deleteEventConfirmResolver = resolve;
      if (deleteEventConfirmMessage) deleteEventConfirmMessage.textContent = message;
      deleteEventConfirmYes.textContent = recurring ? 'This event' : 'Delete';
      deleteEventConfirmCancel.classList.toggle('hidden', recurring);
      deleteEventConfirmAll.classList.toggle('hidden', !recurring);
      deleteEventConfirmModal?.classList.remove("hidden");
      deleteEventConfirmYes?.focus();
    });
  }

  function finishDeleteConfirmation(confirmed) {
    deleteEventConfirmModal?.classList.add("hidden");
    if (deleteEventConfirmResolver) {
      deleteEventConfirmResolver(confirmed);
      deleteEventConfirmResolver = null;
    }
  }

  deleteEventConfirmYes?.addEventListener("click", () => finishDeleteConfirmation(true));
  deleteEventConfirmAll?.addEventListener("click", () => finishDeleteConfirmation('all'));
  deleteEventConfirmCancel?.addEventListener("click", () => finishDeleteConfirmation(false));
  deleteEventConfirmClose?.addEventListener("click", () => finishDeleteConfirmation(false));
  deleteEventConfirmModal?.addEventListener("click", (event) => {
    if (event.target === deleteEventConfirmModal) finishDeleteConfirmation(false);
  });

  function showScheduleCrudLoading(message) {
    scheduleCrudLoadingCount += 1;
    if (scheduleCrudLoadingMessage) scheduleCrudLoadingMessage.textContent = message;
    if (scheduleCrudLoadingOverlay) {
      scheduleCrudLoadingOverlay.classList.add("show");
      scheduleCrudLoadingOverlay.setAttribute("aria-busy", "true");
    }
  }

  function hideScheduleCrudLoading() {
    scheduleCrudLoadingCount = Math.max(0, scheduleCrudLoadingCount - 1);
    if (scheduleCrudLoadingCount === 0 && scheduleCrudLoadingOverlay) {
      scheduleCrudLoadingOverlay.classList.remove("show");
      scheduleCrudLoadingOverlay.setAttribute("aria-busy", "false");
    }
  }

  let currentView = "monthly"; // Default view
  let displayedDate = new Date();
  let rawScheduleEvents = [];
  let isEditing = false; // To track if the modal is for editing

  let activeEventContext = null;

  // --- Request and Feedback Helpers ---

  // Retrieve the CSRF token required by schedule API requests.
  function getCsrfToken() {
    const cookie = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='));
    return cookie ? decodeURIComponent(cookie.split('=')[1]) : '';
  }

  // Build request headers for JSON and multipart schedule API calls.
  function requestHeaders(includeJson = false) {
    const headers = { 'X-CSRFToken': getCsrfToken() };
    if (includeJson) headers['Content-Type'] = 'application/json';
    return headers;
  }

  // Show the result of changing walk-in availability.
  function showWalkInFeedback(message, isError = false) {
    if (!walkInFeedback) return;
    walkInFeedback.textContent = message;
    walkInFeedback.className = `calendar-sync-status${isError ? ' error' : ''}`;
  }

  // --- Walk-in Availability ---

  // Save the faculty member's walk-in availability preference.
  if (walkInToggle) {
    walkInToggle.addEventListener('change', async () => {
      const enabled = walkInToggle.checked;
      walkInToggle.disabled = true;
      try {
        const response = await fetch('/faculty/api/walk-ins/preference/', {
          method: 'POST',
          headers: requestHeaders(true),
          body: JSON.stringify({ enabled }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || 'Unable to update walk-in availability.');
        walkInToggle.checked = data.walk_ins_enabled;
        showWalkInFeedback(data.walk_ins_enabled
          ? 'Students can now join your walk-in queue.'
          : 'Walk-in queue is closed to new students.');
        facultyFeedback?.showToast('Walk-in availability updated successfully.');
      } catch (error) {
        walkInToggle.checked = !enabled;
        showWalkInFeedback(error.message, true);
        facultyFeedback?.showToast(error.message, true);
      } finally {
        walkInToggle.disabled = false;
      }
    });
  }

  // --- Calendar Data and API ---

  // Store the schedule returned by the server for calendar rendering.
  const facultySchedule = { name: null, schedule: [] };
  // Keep the profile preference separate from whether Google is connected.
  // Local-only mode must never ask the user about Google Calendar.
  let calendarSyncEnabled = false;

  let initialScheduleLoad = true;

  // Fetch schedule events, normalize them, and refresh the calendar display.
  async function fetchEventsFromApi(sync = false, background = false) {
    const initial = initialScheduleLoad;
    initialScheduleLoad = false;
    // The schedule page already has one page-level navigation skeleton. Keep
    // only the calendar-region fallback for direct loads; a second sidebar
    // skeleton makes the initial transition look duplicated.
    const finishCalendar = initial ? window.facultyInitialLoading?.(document.querySelector('.calendar-wrapper'), 'schedule', 'calendar') : null;
    const finishActivities = null;
    if (!initial && !background) showScheduleCrudLoading(sync ? "Syncing Google Calendar..." : "Loading schedule...");
    try {
      const res = await fetch(`/faculty/api/events/${sync ? '?sync=1' : ''}`);
      if (!res.ok) {
        if (calendarSyncStatus) {
          calendarSyncStatus.textContent = 'Unable to load schedule.';
          calendarSyncStatus.className = 'calendar-sync-status error';
        }
        return;
      }
      const data = await res.json();
      const events = data.events || [];
      calendarSyncEnabled = Boolean(data.sync_enabled);
      rawScheduleEvents = events;

      facultySchedule.schedule = window.FacSyncCalendar.buildSchedule(events, displayedDate);
      if (calendarSyncStatus) {
        calendarSyncStatus.textContent = data.sync_error
          ? `Google sync failed: ${data.sync_error}`
          : `Google Calendar synced · ${events.length} event${events.length === 1 ? '' : 's'}`;
        calendarSyncStatus.className = `calendar-sync-status${data.sync_error ? ' error' : ''}`;
        if (sync && !data.calendar_connected) {
          calendarSyncStatus.textContent = '';
          calendarSyncStatus.className = 'calendar-sync-status';
        }
        if (!data.sync_error && !data.sync_performed && !(sync && !data.calendar_connected)) {
          calendarSyncStatus.textContent = !data.calendar_connected
            ? 'Connect Google Calendar in your profile to import events.'
            : !data.sync_enabled
              ? 'Google Calendar sync is disabled in your profile.'
              : 'Schedule loaded. Click Sync to refresh Google Calendar events.';
        }
      }
      renderCalendar();
      return data;
    } catch (err) {
      console.error('Failed to fetch events', err);
      if (calendarSyncStatus) {
        calendarSyncStatus.textContent = 'Unable to load schedule. Please try Sync again.';
        calendarSyncStatus.className = 'calendar-sync-status error';
      }
      return null;
    } finally {
      finishCalendar?.();
      finishActivities?.();
      if (!initial && !background) hideScheduleCrudLoading();
    }
  }

  // --- Schedule CSV Upload ---

  // Display validation, upload, or deletion feedback for schedule CSV actions.
  function setScheduleUploadStatus(message, isError = false) {
    if (!scheduleUploadStatus) return;
    scheduleUploadStatus.textContent = message;
    scheduleUploadStatus.className = `calendar-sync-status${isError ? " error" : ""}`;
  }

  // Render the unified uploaded schedule in the preview modal.
  function renderSchedulePreview(rows) {
    if (!schedulePreviewCard || !schedulePreviewBody || !schedulePreviewHead) return;
    schedulePreviewHead.innerHTML = "";
    schedulePreviewColumns.forEach((column) => {
      const th = document.createElement("th");
      th.textContent = column.label;
      schedulePreviewHead.appendChild(th);
    });
    ["Uploader", "Actions"].forEach((label) => {
      const th = document.createElement("th");
      th.textContent = label;
      schedulePreviewHead.appendChild(th);
    });
    schedulePreviewBody.innerHTML = "";
    rows.forEach((row) => {
      const tr = document.createElement("tr");
      schedulePreviewColumns.map((column) => row[column.key] || "").concat(row.uploader_label || "Uploader unknown")
        .forEach((value) => {
          const td = document.createElement("td");
          td.textContent = value;
          tr.appendChild(td);
        });
      const actionCell = document.createElement("td");
      actionCell.className = "schedule-preview-actions-cell";
      const editButton = document.createElement("button");
      editButton.type = "button";
      editButton.className = "schedule-preview-edit-btn";
      editButton.dataset.eventId = String(row.id);
      editButton.textContent = "Edit";
      actionCell.appendChild(editButton);
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "schedule-preview-delete-btn";
      deleteButton.dataset.eventId = String(row.id);
      deleteButton.textContent = "Delete";
      actionCell.appendChild(deleteButton);
      tr.appendChild(actionCell);
      schedulePreviewBody.appendChild(tr);
    });
    if (schedulePreviewCount) {
      schedulePreviewCount.textContent = `${rows.length} row${rows.length === 1 ? "" : "s"}`;
    }
    if (schedulePreviewEmpty) schedulePreviewEmpty.classList.toggle("hidden", rows.length > 0);
    if (schedulePreviewModal) schedulePreviewModal.classList.remove("hidden");
  }

  function openUploadedScheduleEditor(row) {
    const dayFrom = row.DAYFROM || "";
    closeSchedulePreview();
    returnToSchedulePreview = true;
    activeEventContext = {
      dateKey: dayFrom,
      eventData: {
        id: row.id,
        title: row.SUBJECT_TITLE || "Untitled event",
        type: "busy",
        description: `${row.SUBJ_CODE || ""} ${row.SECTION || ""}`.trim(),
        location: row.ROOM || "",
        date: dayFrom,
        isRecurring: Boolean(row.RECURRING_DAY),
        dayOfWeek: (row.RECURRING_DAY || "").toLowerCase(),
        startMonth: dayFrom ? Number(dayFrom.slice(5, 7)) : null,
        endMonth: row.DAYTO ? Number(row.DAYTO.slice(5, 7)) : null,
        startDate: dayFrom,
        endDate: row.DAYTO || dayFrom,
        startTime: row.TIMEFROM || "00:00",
        endTime: row.TIMETO || "00:00",
      },
      // Upload Preview edits represent the complete imported schedule entry.
      editScope: "all",
      editScopePrompted: true,
    };
    openAddEventModalForEdit();
  }

  schedulePreviewBody?.addEventListener("click", async (event) => {
    const deleteButton = event.target.closest(".schedule-preview-delete-btn");
    if (deleteButton) {
      const row = schedulePreviewRows.find((item) => String(item.id) === deleteButton.dataset.eventId);
      if (!row || !(await askDeleteConfirmation("Delete this uploaded schedule entry? This cannot be undone."))) return;
      deleteButton.disabled = true;
      showScheduleCrudLoading("Deleting uploaded schedule entry...");
      fetch("/faculty/api/schedule/clear/", {
        method: "POST",
        headers: requestHeaders(true),
        body: JSON.stringify({ event_ids: [row.id] }),
      })
        .then(async (response) => {
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(data.error || "Unable to delete schedule entry.");
          facultyFeedback?.showToast("Uploaded schedule entry deleted.");
          await fetchEventsFromApi();
          await loadSchedulePreview();
        })
        .catch((error) => {
          deleteButton.disabled = false;
          facultyFeedback?.showToast(error.message, true);
        })
        .finally(() => hideScheduleCrudLoading());
      return;
    }
    const editButton = event.target.closest(".schedule-preview-edit-btn");
    if (!editButton) return;
    const row = schedulePreviewRows.find((item) => String(item.id) === editButton.dataset.eventId);
    if (row) openUploadedScheduleEditor(row);
  });

  schedulePreviewSearch?.addEventListener("input", () => {
    const query = schedulePreviewSearch.value.trim().toLowerCase();
    const filteredRows = schedulePreviewRows.filter((row) => Object.values(row)
      .some((value) => String(value ?? "").toLowerCase().includes(query)));
    renderSchedulePreview(filteredRows);
  });

  // Hide the uploaded schedule preview modal.
  function closeSchedulePreview() {
    if (schedulePreviewModal) schedulePreviewModal.classList.add("hidden");
  }

  function closeBulkDeleteEventsModal() {
    if (bulkDeleteEventsModal) bulkDeleteEventsModal.classList.add("hidden");
    bulkDeleteEventIds = new Set();
  }

  function updateBulkDeleteButton() {
    if (bulkDeleteEventsConfirm) {
      bulkDeleteEventsConfirm.disabled = bulkDeleteEventIds.size === 0;
      bulkDeleteEventsConfirm.textContent = bulkDeleteEventIds.size
        ? `Delete Selected (${bulkDeleteEventIds.size})`
        : "Delete Selected";
    }
  }

  function getDeletableScheduleEvents() {
    const eventsById = new Map();
    facultySchedule.schedule.forEach((dayEntry) => {
      dayEntry.events.forEach((event) => {
        if (event.id === undefined || event.id === null || event.isConsultation || event.isCsvUpload) return;
        const key = String(event.id);
        if (!eventsById.has(key)) {
          eventsById.set(key, { ...event, firstDate: dayEntry.date });
        }
      });
    });
    return [...eventsById.values()].sort((a, b) => {
      const titleOrder = String(a.title || "").localeCompare(String(b.title || ""));
      return titleOrder || String(a.firstDate || "").localeCompare(String(b.firstDate || ""));
    });
  }

  function renderBulkDeleteEvents() {
    if (!bulkDeleteEventsList) return;
    bulkDeleteEventsList.innerHTML = "";
    bulkDeleteEventIds = new Set();
    const events = getDeletableScheduleEvents();
    if (bulkDeleteEventsEmpty) bulkDeleteEventsEmpty.classList.toggle("hidden", events.length > 0);

    events.forEach((event) => {
      const label = document.createElement("label");
      label.className = "bulk-delete-event-option";

      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = String(event.id);
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) bulkDeleteEventIds.add(String(event.id));
        else bulkDeleteEventIds.delete(String(event.id));
        updateBulkDeleteButton();
      });

      const details = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = event.title || "Untitled event";
      const meta = document.createElement("small");
      meta.textContent = `${event.isRecurring ? "Recurring" : event.firstDate || "Date not set"} · ${formatEventTime(event)}`;
      details.appendChild(title);
      details.appendChild(meta);
      label.appendChild(checkbox);
      label.appendChild(details);
      bulkDeleteEventsList.appendChild(label);
    });
    updateBulkDeleteButton();
  }

  async function deleteSelectedEvents() {
    const eventIds = [...bulkDeleteEventIds].map(Number);
    if (!eventIds.length) return;
    const confirmed = await askDeleteConfirmation(
      `Delete ${eventIds.length} selected event${eventIds.length === 1 ? "" : "s"}?`,
    );
    if (!confirmed) return;

    showScheduleCrudLoading("Deleting selected events...");
    try {
      const response = await fetch("/faculty/api/events/bulk-delete/", {
        method: "POST",
        headers: requestHeaders(true),
        body: JSON.stringify({ event_ids: eventIds }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Unable to delete selected events.");
      closeBulkDeleteEventsModal();
      facultyFeedback?.showToast(`${data.deleted_count} event${data.deleted_count === 1 ? "" : "s"} deleted successfully.`);
      await fetchEventsFromApi();
    } catch (error) {
      facultyFeedback?.showToast(error.message, true);
    } finally {
      hideScheduleCrudLoading();
    }
  }

  if (bulkDeleteEventsBtn) {
    bulkDeleteEventsBtn.addEventListener("click", () => {
      renderBulkDeleteEvents();
      if (bulkDeleteEventsModal) bulkDeleteEventsModal.classList.remove("hidden");
    });
  }
  bulkDeleteEventsClose?.addEventListener("click", closeBulkDeleteEventsModal);
  bulkDeleteEventsCancel?.addEventListener("click", closeBulkDeleteEventsModal);
  bulkDeleteEventsConfirm?.addEventListener("click", deleteSelectedEvents);
  bulkDeleteEventsModal?.addEventListener("click", (event) => {
    if (event.target === bulkDeleteEventsModal) closeBulkDeleteEventsModal();
  });

  if (schedulePreviewClose) schedulePreviewClose.addEventListener("click", closeSchedulePreview);
  if (schedulePreviewModal) {
    schedulePreviewModal.addEventListener("click", (event) => {
      if (event.target === schedulePreviewModal) closeSchedulePreview();
    });
  }

  async function loadSchedulePreview() {
    schedulePreviewEventIds = [];
    schedulePreviewHasOtherUploader = false;
    if (clearScheduleBtn) clearScheduleBtn.disabled = true;
    const response = await fetch(viewUploadPreviewBtn.dataset.previewUrl, {
      headers: requestHeaders(),
      cache: "no-store",
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load schedule preview.");
    schedulePreviewColumns = data.template_columns || [];
    const rows = data.preview || [];
    schedulePreviewRows = rows;
    schedulePreviewEventIds = rows.map((row) => row.id);
    schedulePreviewHasOtherUploader = rows.some((row) => row.uploaded_by_other);
    renderSchedulePreview(rows);
    if (clearScheduleBtn) clearScheduleBtn.disabled = rows.length === 0;
  }

  if (viewUploadPreviewBtn) {
    viewUploadPreviewBtn.addEventListener("click", async () => {
      viewUploadPreviewBtn.disabled = true;
      showScheduleCrudLoading("Loading upload preview...");
      try {
        await loadSchedulePreview();
      } catch (error) {
        facultyFeedback?.showToast(error.message, true);
      } finally {
        hideScheduleCrudLoading();
        viewUploadPreviewBtn.disabled = false;
      }
    });
  }

  // Validate and upload a faculty schedule CSV file.
  async function uploadSchedule(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setScheduleUploadStatus("Please choose a .csv file.", true);
      return;
    }
    if (scheduleUploadInProgress) return;
    scheduleUploadInProgress = true;

    // Do not send the CSV to the server until the user makes an explicit choice.
    const syncToGoogle = await askGoogleCalendarSync();
    if (syncToGoogle === null) {
      setScheduleUploadStatus("Schedule upload cancelled.");
      if (scheduleCsvInput) scheduleCsvInput.value = "";
      scheduleUploadInProgress = false;
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    formData.append("sync_to_google", String(syncToGoogle));
    if (uploadScheduleBtn) {
      uploadScheduleBtn.disabled = true;
      uploadScheduleBtn.textContent = "Uploading...";
    }
    setScheduleUploadStatus("Validating and saving schedule...");
    showScheduleCrudLoading("Uploading schedule...");
    try {
      let data;
      let confirmed = false;
      while (true) {
        const response = await fetch("/faculty/api/schedule/upload/", {
          method: "POST",
          headers: requestHeaders(),
          body: formData,
        });
        data = await response.json().catch(() => ({}));
        if (response.status === 409 && data.requires_confirmation && !confirmed) {
          const changes = data.changes || {};
          hideScheduleCrudLoading();
          const shouldContinue = await askScheduleUploadConfirmation(changes);
          if (!shouldContinue) throw new Error("Schedule upload cancelled.");
          showScheduleCrudLoading("Uploading schedule...");
          formData.append("confirm_upload", "true");
          formData.set("preview_token", data.preview_token);
          confirmed = true;
          continue;
        }
        if (!response.ok) {
          const details = [data.error || "Unable to upload schedule.", ...(data.errors || [])].join(" ");
          throw new Error(details);
        }
        break;
      }
      setScheduleUploadStatus([data.message || "Schedule uploaded successfully.", ...(data.errors || [])].join(' '));
      facultyFeedback?.showToast(data.message || "Schedule uploaded successfully.");
      await fetchEventsFromApi();
      await loadSchedulePreview();
    } catch (error) {
      setScheduleUploadStatus(error.message, true);
      facultyFeedback?.showToast(error.message, true);
    } finally {
      if (uploadScheduleBtn) {
        uploadScheduleBtn.disabled = false;
        uploadScheduleBtn.textContent = "Upload Schedule";
      }
      if (scheduleCsvInput) scheduleCsvInput.value = "";
      scheduleUploadInProgress = false;
      hideScheduleCrudLoading();
    }
  }

  if (uploadScheduleBtn && scheduleCsvInput) {
    uploadScheduleBtn.addEventListener("click", () => scheduleCsvInput.click());
    scheduleCsvInput.addEventListener("change", () => uploadSchedule(scheduleCsvInput.files[0]));
  }

  if (clearScheduleBtn) {
    clearScheduleBtn.addEventListener("click", async () => {
      if (!schedulePreviewEventIds.length) return;
      const warning = schedulePreviewHasOtherUploader
        ? "This will delete all previewed schedule entries, including entries uploaded by someone else, such as your College Head. This cannot be undone. Continue?"
        : "This will delete all previewed schedule entries. This cannot be undone. Continue?";
      if (!(await askDeleteConfirmation(warning))) return;
      clearScheduleBtn.disabled = true;
      setScheduleUploadStatus("Deleting schedule...");
      showScheduleCrudLoading("Deleting schedule...");
      try {
        const response = await fetch("/faculty/api/schedule/clear/", {
          method: "POST",
          headers: requestHeaders(true),
          body: JSON.stringify({ event_ids: schedulePreviewEventIds }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "Unable to delete schedule.");
        if (schedulePreviewBody) schedulePreviewBody.innerHTML = "";
        if (schedulePreviewEmpty) schedulePreviewEmpty.classList.remove("hidden");
        schedulePreviewEventIds = [];
        schedulePreviewHasOtherUploader = false;
        closeSchedulePreview();
        setScheduleUploadStatus("Schedule deleted. You can upload a new CSV now.");
        facultyFeedback?.showToast("Schedule deleted successfully.");
        await fetchEventsFromApi();
      } catch (error) {
        setScheduleUploadStatus(error.message, true);
        facultyFeedback?.showToast(error.message, true);
      } finally {
        clearScheduleBtn.disabled = schedulePreviewEventIds.length === 0;
        hideScheduleCrudLoading();
      }
    });
  }

  // --- Event CRUD and Display Helpers ---

  // Create a new schedule event through the faculty API.
  async function addEvent(eventData, syncToGoogle) {
    showScheduleCrudLoading("Saving schedule...");
    try {
      const payload = {
        title: eventData.title,
        description: eventData.description,
        location: eventData.location,
        event_type: eventData.type,
        date: eventData.date || null,
        day_of_week: eventData.dayOfWeek || '',
        start_month: eventData.startMonth || null,
        end_month: eventData.endMonth || null,
        start_date: eventData.startDate || null,
        end_date: eventData.endDate || null,
        start_time: timeValue(eventData.startTime),
        end_time: timeValue(eventData.endTime),
        sync_to_google: syncToGoogle,
      };
      const res = await window.FacSyncManualOverlap.request('/faculty/api/events/', {
        method: 'POST',
        headers: requestHeaders(true),
        body: JSON.stringify(payload),
      }, { pause: hideScheduleCrudLoading, resume: () => showScheduleCrudLoading('Saving schedule...') });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.error || 'Failed to create event.');
      }
      const data = await res.json();
      // Refresh events from server
      await fetchEventsFromApi();
      return data;
    } catch (err) {
      console.error('Error creating event', err);
      throw err;
    } finally {
      hideScheduleCrudLoading();
    }
  }

  // Format an event's time range for calendar and modal labels.
  function formatEventTime(eventData) {
    if (eventData.type === "on-leave") return "All Day";
    return `${formatTime12(eventData.startTime)}${eventData.endTime ? ` - ${formatTime12(eventData.endTime)}` : ""}`;
  }

  // Convert a 24-hour time value into a readable 12-hour format.
  function formatTime12(timeValue) {
    if (!timeValue) return "";

    const timePart = String(timeValue).split("T").pop().split(" ").pop();
    const match = timePart.match(/^(\d{1,2}):(\d{2})/);
    if (!match) return timeValue;

    const hour24 = Number(match[1]);
    const minutes = match[2];
    const period = hour24 >= 12 ? "PM" : "AM";
    const hour12 = hour24 % 12 || 12;
    return `${hour12}:${minutes} ${period}`;
  }

  // Open a modal listing every event for a selected calendar day.
  function openDayScheduleModal(dateKey, dayLabel, events) {
    const modal = document.getElementById("dayScheduleModal");
    const titleEl = document.getElementById("dayScheduleTitle");
    const listEl = document.getElementById("dayScheduleList");

    if (!modal || !titleEl || !listEl) return;

    titleEl.textContent = `Schedule for ${dayLabel}`;
    listEl.innerHTML = "";

    events.forEach((eventData) => {
      const item = document.createElement("li");
      item.innerHTML = `
        <div class="details-item-title">
          <span>${eventData.title}</span>
          <span class="details-item-type type-${eventData.type || "busy"}">${eventData.type || "busy"}</span>
        </div>
        <div class="details-item-meta">${formatEventTime(eventData)}</div>
      `;
      item.addEventListener("click", () => {
        openEventModal(eventData, dateKey);
        modal.classList.add("hidden");
      });
      listEl.appendChild(item);
    });

    modal.classList.remove("hidden");
  }

  // Show the selected event's details and available actions.
  function openEventModal(eventData, dateKey) {
    const modal = document.getElementById("eventDetailModal");
    const titleEl = document.getElementById("eventDetailTitle");
    const typeEl = document.getElementById("eventDetailType");
    const timeEl = document.getElementById("eventDetailTime");
    const descriptionEl = document.getElementById("eventDetailDescription");
    const locationEl = document.getElementById("eventDetailLocation");
    const editBtn = document.getElementById("editEventBtn");
    const removeBtn = document.getElementById("removeEventBtn");

    if (!modal || !titleEl || !typeEl || !timeEl || !descriptionEl || !removeBtn) return;

    activeEventContext = { dateKey, eventData };
    titleEl.textContent = eventData.title;
    typeEl.textContent = eventData.status || eventData.type || "busy";
    typeEl.className = `event-detail-type type-${eventData.type || "busy"}`;
    timeEl.textContent = formatEventTime(eventData);
    descriptionEl.textContent = (eventData.displayDescription ?? eventData.description) || "No description provided.";
    if (eventData.isConsultation) {
      descriptionEl.classList.add("consultation-note");
      descriptionEl.setAttribute("data-note-clamp", "");
      window.FacSyncConsultationNotes?.refresh(descriptionEl);
    } else {
      window.FacSyncConsultationNotes?.clearClamp(descriptionEl);
    }
    if (locationEl) locationEl.textContent = eventData.location || "Not specified.";
    const isUploadedEvent = Boolean(eventData.is_csv_upload || eventData.isCsvUpload);
    if (editBtn) {
      editBtn.disabled = isUploadedEvent;
      editBtn.title = isUploadedEvent
        ? "Edit uploaded schedules from Upload preview."
        : "Edit event";
    }
    if (editBtn) editBtn.style.display = eventData.isConsultation || isUploadedEvent ? "none" : "";
    removeBtn.style.display = eventData.isConsultation || isUploadedEvent ? "none" : "";
    removeBtn.disabled = isUploadedEvent;
    removeBtn.title = isUploadedEvent
      ? "Delete uploaded schedules from Upload preview."
      : "Delete event";
    modal.classList.remove("hidden");

    removeBtn.onclick = () => {
      askDeleteConfirmation(
        eventData.isRecurring
          ? `Delete this occurrence of "${eventData.title}" or all recurring events, including edited occurrences?`
          : `Are you sure you want to delete "${eventData.title}"?`,
        eventData.isRecurring,
      ).then((confirmed) => {
        if (confirmed) {
          deleteEvent(dateKey, eventData, confirmed === 'all' ? 'all' : 'this');
          modal.classList.add("hidden");
        }
      });
    };

    if (editBtn) {
      editBtn.onclick = () => {
        openAddEventModalForEdit();
      };
    }
  }

  // Delete a schedule event from the API or remove it from local state.
  async function deleteEvent(dateKey, eventToDelete, scope = 'this') {
    showScheduleCrudLoading("Deleting schedule...");
    try {
      if (eventToDelete.id) {
        try {
          const occurrenceQuery = scope === 'this' && eventToDelete.isRecurring && dateKey
            ? `?occurrence_date=${encodeURIComponent(dateKey)}`
            : '';
          const res = await fetch(`/faculty/api/events/${eventToDelete.id}/${occurrenceQuery}`, {
            method: 'DELETE',
            headers: requestHeaders(),
          });
          if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            throw new Error(data.error || 'Failed to delete event.');
          }
          await fetchEventsFromApi();
          facultyFeedback?.showToast('Schedule event deleted successfully.');
          return;
        } catch (err) {
          console.error('Error deleting event', err);
          facultyFeedback?.showToast(err.message || 'Failed to delete event.', true);
          return;
        }
      }

      // Fallback to client-side removal for events without id
      const dayEntry = facultySchedule.schedule.find((entry) => entry.date === dateKey);
      if (dayEntry) {
        dayEntry.events = dayEntry.events.filter((event) => event !== eventToDelete);
        if (dayEntry.events.length === 0) {
          facultySchedule.schedule = facultySchedule.schedule.filter((entry) => entry.date !== dateKey);
        }
        renderCalendar();
        facultyFeedback?.showToast('Schedule event deleted successfully.');
      }
    } finally {
      hideScheduleCrudLoading();
    }
  }

  // --- Calendar Rendering ---

  // Render the current schedule in monthly, weekly, or daily view.
  function renderCalendar() {
    if (!calendarGrid || !legendList) return;

    calendarGrid.innerHTML = "";
    legendList.innerHTML = "";

    let daysToRender;
    const today = displayedDate;
    const year = today.getFullYear();
    const monthIndex = today.getMonth();
    const monthNumber = String(monthIndex + 1).padStart(2, "0");
    const monthName = today.toLocaleDateString("en-US", { month: "short" });
    const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();
    const firstDayOfMonth = new Date(year, monthIndex, 1).getDay();
    if (monthSelect) {
      monthSelect.value = String(monthIndex);
    }
    if (yearSelect) yearSelect.value = String(year);

    if (currentView === "monthly") {
      daysToRender = [
        ...Array.from({ length: firstDayOfMonth }, () => 0),
        ...Array.from({ length: daysInMonth }, (_, i) => i + 1),
      ];
      calendarGrid.classList.remove("daily-view-grid");
      calendarGrid.style.gridTemplateColumns = "";
      if (dayLabels) dayLabels.style.display = "";
    } else if (currentView === "weekly") {
      const dayOfMonth = today.getDate();
      const dayOfWeek = today.getDay(); // Sun=0
      const weekStart = dayOfMonth - dayOfWeek;
      daysToRender = Array.from({ length: 7 }, (_, i) => weekStart + i);
      calendarGrid.classList.remove("daily-view-grid");
      calendarGrid.style.gridTemplateColumns = "";
      if (dayLabels) dayLabels.style.display = "";
    } else {
      // daily
      if (dayLabels) dayLabels.style.display = "none";
      calendarGrid.style.gridTemplateColumns = "auto 1fr";
      calendarGrid.classList.add("daily-view-grid");

      const timeScale = document.createElement("div");
      timeScale.className = "time-scale";

      const dayContent = document.createElement("div");
      dayContent.className = "day-content";

      const hourHeight = 60; // 60px per hour.
      const dayStartHour = 6;
      const dayEndHour = 18;

      // Keep the daily faculty schedule limited to the requested 6 AM–6 PM window.
      for (let i = dayStartHour; i <= dayEndHour; i++) {
        const timeLabel = document.createElement("div");
        timeLabel.className = "time-label";
        timeLabel.textContent = formatTime12(`${i}:00`);
        timeLabel.style.height = `${i === dayEndHour ? 0 : hourHeight}px`;
        if (i === dayEndHour) timeLabel.classList.add("time-label-end");
        timeScale.appendChild(timeLabel);

        if (i === dayEndHour) continue;
        const gridLine = document.createElement("div");
        gridLine.className = "time-grid-line";
        gridLine.style.height = `${hourHeight}px`;
        dayContent.appendChild(gridLine);
      }

      calendarGrid.appendChild(timeScale);
      calendarGrid.appendChild(dayContent);

      const day = today.getDate();
      const dateKey = `${year}-${monthNumber}-${String(day).padStart(2, "0")}`;
      const dayEntry = facultySchedule.schedule.find(
        (entry) => entry.date === dateKey,
      );

      if (dayEntry) {
        const visibleEvents = dayEntry.events;

        visibleEvents.forEach((event) => {
          const item = document.createElement("div");
          item.className = "slot-item";
          item.classList.add(`slot-type-${event.type || "busy"}`);
          item.innerHTML = `
            <div>
                <strong>${event.title}</strong>
                ${formatEventTime(event)}
            </div>
          `;
          item.addEventListener("click", () => openEventModal(event, dateKey));

          if (!event.startTime || !event.endTime) {
            item.classList.add("all-day-item");
            dayContent.appendChild(item);
            const legendItem = document.createElement("li");
            legendItem.textContent = window.FacSyncCalendar.activityLabel(event, monthName, day);
            legendList.appendChild(legendItem);
            return;
          }

          const [startHour, startMinute] = event.startTime
            .split(":")
            .map(Number);
          const [endHour, endMinute] = event.endTime.split(":").map(Number);
          const eventStartMinutes = startHour * 60 + startMinute;
          const eventEndMinutes = endHour * 60 + endMinute;
          const visibleStartMinutes = Math.max(eventStartMinutes, dayStartHour * 60);
          const visibleEndMinutes = Math.min(eventEndMinutes, dayEndHour * 60);

          // Skip events outside the visible daily range and clip overlapping events to it.
          if (visibleEndMinutes <= visibleStartMinutes) return;

          const top =
            ((visibleStartMinutes - dayStartHour * 60) / 60) * hourHeight;
          const durationMinutes = visibleEndMinutes - visibleStartMinutes;
          const height = (durationMinutes / 60) * hourHeight;

          item.style.position = "absolute";
          item.style.top = `${top}px`;
          item.style.height = `${height - 4}px`; // -4 for padding/border visual adjustment
          item.style.left = "8px";
          item.style.right = "8px";
          item.style.zIndex = "1";

          dayContent.appendChild(item);

          const legendItem = document.createElement("li");
          legendItem.textContent = window.FacSyncCalendar.activityLabel(event, monthName, day);
          legendList.appendChild(legendItem);
        });

      }
      return; // Exit before the generic loop for monthly/weekly views
    }

    daysToRender.forEach((day) => {
      const column = document.createElement("div");
      column.className = "day-column";

      const header = document.createElement("div");
      header.className = "day-header";

      if (day > 0 && day <= daysInMonth) {
        const date = new Date(year, monthIndex, day);
        const dayOfWeek = date.toLocaleDateString("en-US", {
          weekday: "short",
        });
        header.textContent = `${dayOfWeek} ${day}`;
        column.appendChild(header);

        const body = document.createElement("div");
        body.className = "day-body";

        const dateKey = `${year}-${monthNumber}-${String(day).padStart(2, "0")}`;
        const dayEntry = facultySchedule.schedule.find(
          (entry) => entry.date === dateKey,
        );

        if (dayEntry) {
          const visibleEvents = dayEntry.events.slice(0, 2);
          const overflowEvents = dayEntry.events.slice(2);

          visibleEvents.forEach((event) => {
            const item = document.createElement("div");
            item.className = "slot-item";
            item.classList.add(`slot-type-${event.type || "busy"}`);
            item.innerHTML = `
                <div>
                    <strong>${event.title}</strong>
                    ${formatEventTime(event)}
                </div>
            `;
            item.addEventListener("click", () => openEventModal(event, dateKey));
            body.appendChild(item);

            const legendItem = document.createElement("li");
            legendItem.textContent = window.FacSyncCalendar.activityLabel(event, monthName, day);
            legendList.appendChild(legendItem);
          });

          if (overflowEvents.length > 0) {
            const overflowBtn = document.createElement("button");
            overflowBtn.className = "overflow-pill";
            overflowBtn.type = "button";
            overflowBtn.textContent = `+${overflowEvents.length} more`;
            overflowBtn.addEventListener("click", (event) => {
              event.stopPropagation();
              openDayScheduleModal(dateKey, `${monthName} ${day}`, dayEntry.events);
            });
            body.appendChild(overflowBtn);
          }
        }
        column.appendChild(body);
      } else {
        column.classList.add("disabled");
      }
      calendarGrid.appendChild(column);
    });
  }

  // Change the active calendar view and render it again.
  if (viewControls) {
    const viewButtons = viewControls.querySelectorAll(".view-btn");
    viewButtons.forEach((button) => {
      button.addEventListener("click", () => {
        viewControls.querySelector(".active").classList.remove("active");
        button.classList.add("active");
        currentView = button.dataset.view;
        updateMonthSelector();
        renderCalendar();
      });
    });
  }

  function updateMonthSelector() {
    if (!monthSelect && !yearSelect) return;
    const monthSelectionEnabled = currentView === "monthly";
    [monthSelect, yearSelect].forEach((select) => {
      if (!select) return;
      select.disabled = !monthSelectionEnabled;
      select.setAttribute("aria-disabled", String(!monthSelectionEnabled));
    });
  }

  function populateMonthSelector() {
    if (!monthSelect) return;
    const currentYear = new Date().getFullYear();
    monthSelect.innerHTML = "";
    for (let month = 0; month < 12; month += 1) {
      const option = document.createElement("option");
      option.value = String(month);
      option.textContent = new Date(2000, month, 1).toLocaleDateString("en-US", {
        month: "long",
      });
      monthSelect.appendChild(option);
    }
    if (yearSelect) {
      yearSelect.innerHTML = "";
      for (let year = currentYear - 1; year <= currentYear + 2; year += 1) {
        const option = document.createElement("option");
        option.value = String(year);
        option.textContent = String(year);
        yearSelect.appendChild(option);
      }
    }
    monthSelect.value = String(displayedDate.getMonth());
    if (yearSelect) yearSelect.value = String(displayedDate.getFullYear());
  }

  function changeDisplayedMonth() {
    const month = Number(monthSelect?.value);
    const year = Number(yearSelect?.value);
    if (!Number.isInteger(year) || !Number.isInteger(month)) return;
    displayedDate = new Date(year, month, 1);
    facultySchedule.schedule = window.FacSyncCalendar.buildSchedule(rawScheduleEvents, displayedDate);
    renderCalendar();
  }

  monthSelect?.addEventListener("change", changeDisplayedMonth);
  yearSelect?.addEventListener("change", changeDisplayedMonth);
  populateMonthSelector();
  updateMonthSelector();

  // --- Add and Edit Event Modal ---

  const addEventModal = document.getElementById("addEventModal");
  const eventDetailModal = document.getElementById("eventDetailModal");
  const dayScheduleModal = document.getElementById("dayScheduleModal");
  const dayScheduleCloseBtns = document.querySelectorAll("[data-close-modal='dayScheduleModal']");
  const openModalBtn = document.getElementById("add-event-btn");
  const closeModalBtn = addEventModal?.querySelector(".modal-close-btn");

  const detailCloseBtns = document.querySelectorAll("[data-close-modal='eventDetailModal']");
  const addEventForm = document.getElementById("addEventForm");
  const eventTypeSelect = document.getElementById("eventType");
  const eventDateGroup = document.getElementById("event-date-group");
  const eventDateInput = document.getElementById("eventDate");
  const eventDayGroup = document.getElementById("event-day-group");
  const eventDayInput = document.getElementById("eventDay");
  const googleCalendarConfirmModal = document.getElementById("googleCalendarConfirmModal");
  const googleCalendarConfirmYes = document.getElementById("googleCalendarConfirmYes");
  const googleCalendarConfirmNo = document.getElementById("googleCalendarConfirmNo");
  const googleCalendarConfirmClose = document.getElementById("googleCalendarConfirmClose");
  let googleCalendarConfirmResolver = null;
  const editScopeConfirmModal = document.getElementById("editScopeConfirmModal");
  const editScopeThis = document.getElementById("editScopeThis");
  const editScopeAll = document.getElementById("editScopeAll");
  const editScopeConfirmClose = document.getElementById("editScopeConfirmClose");
  let editScopeConfirmResolver = null;
  let eventSaveInProgress = false;

  function closeEventEditor() {
    if (addEventModal) addEventModal.classList.add("hidden");
    isEditing = false;
    activeEventContext = null;
  }

  function closeEventDetailModal() {
    if (eventDetailModal) eventDetailModal.classList.add("hidden");
    activeEventContext = null;
  }

  function askGoogleCalendarSync() {
    if (!calendarSyncEnabled) return Promise.resolve(false);
    return new Promise((resolve) => {
      googleCalendarConfirmResolver = resolve;
      googleCalendarConfirmModal.classList.remove("hidden");
      googleCalendarConfirmYes.focus();
    });
  }

  function finishGoogleCalendarConfirmation(syncToGoogle) {
    if (googleCalendarConfirmModal) googleCalendarConfirmModal.classList.add("hidden");
    if (googleCalendarConfirmResolver) {
      googleCalendarConfirmResolver(syncToGoogle);
      googleCalendarConfirmResolver = null;
    }
  }

  googleCalendarConfirmYes?.addEventListener("click", () => finishGoogleCalendarConfirmation(true));
  googleCalendarConfirmNo?.addEventListener("click", () => finishGoogleCalendarConfirmation(false));
  googleCalendarConfirmClose?.addEventListener("click", () => finishGoogleCalendarConfirmation(null));

  function askEditScope() {
    return new Promise((resolve) => {
      editScopeConfirmResolver = resolve;
      editScopeConfirmModal?.classList.remove("hidden");
      editScopeAll?.focus();
    });
  }

  function finishEditScope(scope) {
    editScopeConfirmModal?.classList.add("hidden");
    if (editScopeConfirmResolver) {
      editScopeConfirmResolver(scope);
      editScopeConfirmResolver = null;
    }
  }

  editScopeThis?.addEventListener("click", () => finishEditScope("this"));
  editScopeAll?.addEventListener("click", () => finishEditScope("all"));
  editScopeConfirmClose?.addEventListener("click", () => finishEditScope(null));

  // Extract the month number from an HTML date or datetime value.
  function monthFromDate(value) {
    return value ? Number(value.slice(5, 7)) : null;
  }

  // Extract the time portion expected by the schedule API.
  function timeValue(value) {
    return value ? value.split('T').pop() : null;
  }
  // Extract the date portion from an HTML datetime value.
  function dateValue(value) {
    return value ? value.split('T')[0] : '';
  }

  // Return the selected recurring weekday, or an empty value for one-time events.
  function selectedRecurringDay() {
    const value = eventDayInput?.value || '';
    return value && value.toLowerCase() !== 'none' ? value : '';
  }

  // Keep the date and time fields in sync with recurring-event selection.
  if (eventDayInput) {
    eventDayInput.addEventListener("change", () => {
      if (eventTypeSelect) eventTypeSelect.dispatchEvent(new Event("change"));
    });
  }

  const timeInputsWrapper = document.getElementById("time-inputs-wrapper");
  const startTimeInput = document.getElementById("eventStartTime");
  const endTimeInput = document.getElementById("eventEndTime");

  // Show and validate the form fields appropriate for the selected event type.
  if (eventTypeSelect && timeInputsWrapper) {
    eventTypeSelect.addEventListener("change", (e) => {
      if (selectedRecurringDay()) {
        if (eventDateGroup) eventDateGroup.style.display = "none";
        if (eventDateInput) eventDateInput.required = false;
      } else if (e.target.value === "on-leave") {
        if (eventDateGroup) eventDateGroup.style.display = "block";
        if (eventDateInput) eventDateInput.required = true;
        timeInputsWrapper.style.display = "none";
        startTimeInput.required = false;
        endTimeInput.required = false;
      } else {
        if (eventDateGroup) eventDateGroup.style.display = "none";
        if (eventDateInput) eventDateInput.required = false;
        timeInputsWrapper.style.display = "grid";
        startTimeInput.required = true;
        endTimeInput.required = true;
      }
    });
  }

  // Reset and open the form for creating a new event.
  function setTextLimits(imported) {
    for (const [id, limit, required] of [['eventTitle', 40, true], ['eventDescription', 200, false], ['eventLocation', 20, true]]) {
      const field = document.getElementById(id);
      field.required = required && !imported;
      if (imported) field.removeAttribute('maxlength');
      else field.maxLength = limit;
    }
  }
  if (openModalBtn && addEventModal) {
    openModalBtn.addEventListener("click", () => {
      isEditing = false;
      activeEventContext = null;
      setTextLimits(false);
      addEventModal.classList.remove("hidden");

      addEventModal.querySelector('h1').textContent = 'Add a New Event';
      addEventModal.querySelector('.eyebrow').textContent = 'Schedule Management';
      addEventModal.querySelector('button[type="submit"]').textContent = 'Add Event';

      addEventForm.reset();
      if (eventDayInput) eventDayInput.value = '';
      if (eventDayInput) eventDayInput.disabled = false;
      if (eventDayGroup) eventDayGroup.classList.remove('hidden');
      if (eventDateGroup) eventDateGroup.classList.remove("hidden");
      if (eventDateInput) {
        const now = new Date();
        eventDateInput.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
      }
      if (eventTypeSelect) eventTypeSelect.dispatchEvent(new Event("change"));
    });
  }

  // Close the add-event modal from its close button.
  if (closeModalBtn && addEventModal) {
    closeModalBtn.addEventListener("click", closeEventEditor);
  }

  // Close the add-event modal when the backdrop is clicked.
  if (addEventModal) {
    addEventModal.addEventListener("click", (e) => {
      if (e.target === addEventModal) {
        closeEventEditor();
      }
    });
  }

  // Close the event-detail modal when its backdrop is clicked.
  if (eventDetailModal) {
    eventDetailModal.addEventListener("click", (e) => {
      if (e.target === eventDetailModal) {
        closeEventDetailModal();
      }
    });
  }

  detailCloseBtns.forEach((btn) => {
    btn.addEventListener("click", closeEventDetailModal);
  });

  // Close the day-schedule modal when its backdrop is clicked.
  if (dayScheduleModal) {
  dayScheduleModal.addEventListener("click", (e) => {
    if (e.target === dayScheduleModal) {
      dayScheduleModal.classList.add("hidden");
    }
  });
}

  // Close the day-schedule modal from its close buttons.
  dayScheduleCloseBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    if (dayScheduleModal) dayScheduleModal.classList.add("hidden");
  });
});
  // Create or update an event from the add-event form submission.
  if (addEventForm) {
    addEventForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (eventSaveInProgress) return;
      eventSaveInProgress = true;
      try {
        const invalidField = Array.from(addEventForm.elements).find(
          (field) => typeof field.checkValidity === "function" && !field.checkValidity(),
        );
        if (invalidField) {
          facultyFeedback?.showToast("Please complete all required fields before saving.", true);
          invalidField.focus();
          return;
        }
        const syncToGoogle = activeEventContext?.eventData?.isGoogleImport ? undefined : await askGoogleCalendarSync();
        if (syncToGoogle === null) {
          facultyFeedback?.showToast("Saving changes was cancelled.", true);
          document.getElementById("eventTitle")?.focus();
          return;
        }
      const recurringDay = selectedRecurringDay();
      const isRecurring = Boolean(recurringDay);
      const startInputValue = document.getElementById("eventStartTime").value;
      const endInputValue = document.getElementById("eventEndTime").value;
        const eventDetails = {
        title: document.getElementById("eventTitle").value,
        type: document.getElementById("eventType").value,
        description: document.getElementById("eventDescription").value,
        location: document.getElementById("eventLocation").value,
        date: isRecurring
          ? null
          : (eventTypeSelect?.value === "on-leave" ? (eventDateInput ? eventDateInput.value : '') : dateValue(startInputValue)),
        dayOfWeek: recurringDay,
        startDate: dateValue(startInputValue),
        endDate: dateValue(endInputValue),
        startMonth: isRecurring ? monthFromDate(dateValue(startInputValue)) : null,
        endMonth: isRecurring ? monthFromDate(dateValue(endInputValue)) : null,
        startTime: startInputValue,
        endTime: endInputValue,
      };
      const wasEditing = isEditing;

      if (isEditing && activeEventContext && activeEventContext.eventData && activeEventContext.eventData.id) {
        // update via API
        showScheduleCrudLoading("Updating schedule...");
        try {
          const payload = {
            title: eventDetails.title,
            description: eventDetails.description,
            location: eventDetails.location,
            event_type: eventDetails.type,
            date: eventDetails.date || null,
            day_of_week: eventDetails.dayOfWeek,
            start_month: eventDetails.startMonth || null,
            end_month: eventDetails.endMonth || null,
            start_date: eventDetails.startDate || null,
            end_date: eventDetails.endDate || null,
            start_time: timeValue(eventDetails.startTime),
            end_time: timeValue(eventDetails.endTime),
            sync_to_google: syncToGoogle,
            edit_scope: activeEventContext.editScope || 'all',
            occurrence_date: activeEventContext.dateKey || null,
          };
          const res = await window.FacSyncManualOverlap.request(`/faculty/api/events/${activeEventContext.eventData.id}/`, {
            method: 'PUT',
            headers: requestHeaders(true),
            body: JSON.stringify(payload),
          }, { pause: hideScheduleCrudLoading, resume: () => showScheduleCrudLoading('Saving schedule...') });
          if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            throw new Error(data.error || 'Failed to update event.');
          }
        } catch (err) {
          console.error('Error updating event', err);
          if (err.name === 'ScheduleOverlapCancelled') return;
          if (calendarSyncStatus) {
            calendarSyncStatus.textContent = err.message;
            calendarSyncStatus.className = 'calendar-sync-status error';
          }
          facultyFeedback?.showToast(err.message, true);
          return;
        } finally {
          hideScheduleCrudLoading();
        }
      } else {
        // create new event
        try {
          await addEvent(eventDetails, syncToGoogle);
        } catch (err) {
          if (err.name === 'ScheduleOverlapCancelled') return;
          if (calendarSyncStatus) {
            calendarSyncStatus.textContent = err.message;
            calendarSyncStatus.className = 'calendar-sync-status error';
          }
          facultyFeedback?.showToast(err.message, true);
          return;
        }
      }

      addEventModal.classList.add("hidden");
      addEventForm.reset();
      if (eventTypeSelect) {
        eventTypeSelect.dispatchEvent(new Event("change"));
      }
      isEditing = false;
      activeEventContext = null;
      facultyFeedback?.showToast(wasEditing
        ? 'Schedule event updated successfully.'
        : 'Schedule event added successfully.');
      await fetchEventsFromApi();
      if (returnToSchedulePreview) {
        returnToSchedulePreview = false;
        await loadSchedulePreview();
      }
      } finally {
        eventSaveInProgress = false;
      }
    });
  }

  // Refresh the schedule from Google Calendar on demand.
  if (syncCalendarBtn) {
    syncCalendarBtn.addEventListener('click', async () => {
      syncCalendarBtn.disabled = true;
      syncCalendarBtn.textContent = 'Syncing...';
      const data = await fetchEventsFromApi(true);
      if (data && !data.calendar_connected) {
        facultyFeedback?.showToast('Please connect Google Calendar first in your profile before syncing.', true);
      }
      syncCalendarBtn.disabled = false;
      syncCalendarBtn.textContent = '↻ Sync';
    });
  }

  // Render cached events immediately, then refresh them from Google in the background.
  fetchEventsFromApi().then((data) => {
    if (data?.calendar_connected && data?.sync_enabled) fetchEventsFromApi(true, true);
  });

  // Open the event form and populate it with the selected event for editing.
  function openAddEventModalForEdit() {
    if (!activeEventContext) return;

    if (activeEventContext.eventData.isRecurring && !activeEventContext.editScopePrompted) {
      askEditScope().then((editScope) => {
        if (!editScope) return;
        activeEventContext.editScope = editScope;
        activeEventContext.editScopePrompted = true;
        openAddEventModalForEdit();
      });
      return;
    }

    activeEventContext.editScope = activeEventContext.editScope || 'all';

    isEditing = true;
    const { dateKey, eventData } = activeEventContext;
    setTextLimits(eventData.isGoogleImport);

    eventDetailModal.classList.add("hidden");
    addEventModal.classList.remove("hidden");

    // Update modal appearance for editing
    addEventModal.querySelector('h1').textContent = 'Edit Event';
    addEventModal.querySelector('.eyebrow').textContent = 'Schedule Management';
    addEventModal.querySelector('button[type="submit"]').textContent = 'Save Changes';

    // Populate form with existing event data
    document.getElementById('eventTitle').value = eventData.title;
    document.getElementById('eventType').value = eventData.type;
    document.getElementById('eventDescription').value = eventData.description || '';
    document.getElementById('eventLocation').value = eventData.location || '';
    let recurringStartDate = dateKey;
    let recurringEndDate = dateKey;
    if (eventData.isRecurring && activeEventContext.editScope !== 'this') {
      if (eventDateGroup) eventDateGroup.classList.add('hidden');
      if (eventDateInput) eventDateInput.required = false;
      if (eventDayGroup) eventDayGroup.classList.remove('hidden');
      if (eventDayInput) eventDayInput.value = eventData.dayOfWeek || '';
      const allocationYear = new Date().getFullYear();
      const endYear = eventData.endMonth < eventData.startMonth ? allocationYear + 1 : allocationYear;
      recurringStartDate = eventData.startDate || (eventData.startMonth
        ? `${allocationYear}-${String(eventData.startMonth).padStart(2, '0')}-01`
        : dateKey);
      recurringEndDate = eventData.endDate || (eventData.endMonth
        ? `${endYear}-${String(eventData.endMonth).padStart(2, '0')}-01`
        : dateKey);
    } else if (eventDayInput) {
      eventDayInput.value = '';
      if (eventDateGroup) eventDateGroup.classList.remove('hidden');
    }
    if (eventDateInput) eventDateInput.value = dateKey;

    eventDayInput.disabled = activeEventContext.editScope === 'this';
    eventDayGroup.classList.toggle('hidden', activeEventContext.editScope === 'this');

    if (eventData.type !== 'on-leave') {
      if (eventDateGroup) eventDateGroup.style.display = "none";
      if (eventDateInput) eventDateInput.required = false;
      timeInputsWrapper.style.display = "grid";
      startTimeInput.required = true;
      endTimeInput.required = true;
      document.getElementById('eventStartTime').value = `${recurringStartDate}T${eventData.startTime || '00:00'}`;
      document.getElementById('eventEndTime').value = `${recurringEndDate}T${eventData.endTime || '00:00'}`;
    } else {
      if (eventDateGroup) eventDateGroup.style.display = "block";
      if (eventDateInput) eventDateInput.required = true;
      timeInputsWrapper.style.display = "none";
      startTimeInput.required = false;
      endTimeInput.required = false;
    }
  }
});

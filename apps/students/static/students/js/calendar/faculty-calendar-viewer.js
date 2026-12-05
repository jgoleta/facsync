const calendarGrid = document.getElementById("calendarGrid");
const legendList = document.getElementById("legendList");
const selectedFacultyName = document.getElementById("selectedFacultyName");
const facultyStatusNotify = document.getElementById("facultyStatusNotify");
const facultyFavorite = document.getElementById("facultyFavorite");
const dayLabels = document.querySelector(".day-labels");
const viewControls = document.querySelector(".view-controls");

// --- Walk-in Queue Elements ---
const joinQueueBtn = document.getElementById("join-queue-btn");
const cancelQueueBtn = document.getElementById("cancel-queue-btn");
const queueInitialState = document.getElementById("queue-initial-state");
const queueActiveState = document.getElementById("queue-active-state");
const queueFacultyName = document.getElementById("queue-faculty-name");
const queueFacultyStatus = document.getElementById("queue-faculty-status");
const queuePosition = document.getElementById("queue-position");
const walkInNote = document.getElementById("walk-in-note");
const queueMessage = document.getElementById("queue-message");
const studentFeedback = window.studentFeedback;
let isCollegeClosed = document.body.dataset.collegeClosed === "true";
let closureReason =
  document.body.dataset.closureReason || "This college is currently closed.";
const closureNotice = document.getElementById("collegeClosureNotice");
let facultyStatus = document.body.dataset.facultyStatus || "";

function updateConsultationBookingAvailability() {
  if (!openModalBtn || isCollegeClosed) return;
  const isOnLeave = facultyStatus === "on_leave";
  openModalBtn.disabled = isOnLeave;
  openModalBtn.textContent = isOnLeave ? "Faculty On Leave" : "Book Consultation";
  openModalBtn.title = isOnLeave
    ? "This faculty member is currently on leave."
    : "";
}

function applyClosureLockdown() {
  if (!isCollegeClosed) return;
  if (closureNotice) {
    closureNotice.textContent = closureReason;
    closureNotice.classList.remove("hidden");
  }
  if (joinQueueBtn) {
    joinQueueBtn.disabled = true;
    joinQueueBtn.textContent = "College Closed";
  }
  if (openModalBtn) {
    openModalBtn.disabled = true;
    openModalBtn.textContent = "College Closed";
  }
  if (queueMessage) {
    queueMessage.textContent =
      "This college is currently closed and not accepting walk-ins.";
  }
}
const facultyId = document.body.dataset.facultyId;
let activeQueue = null;

let currentView = "monthly"; // Default view

function getCsrfToken() {
  const cookie = document.cookie
    .split("; ")
    .find((row) => row.startsWith("csrftoken="));
  return cookie ? decodeURIComponent(cookie.split("=")[1]) : "";
}

async function readApiResponse(response, fallbackMessage) {
  const body = await response.text();
  try {
    return body ? JSON.parse(body) : {};
  } catch (error) {
    return {
      error: response.ok
        ? fallbackMessage
        : `The server could not complete the request (${response.status}). Please try again.`,
    };
  }
}

function updateFacultyStatusSubscriptionButton(subscribed) {
  if (!facultyStatusNotify) return;
  facultyStatusNotify.dataset.subscribed = String(subscribed);
  facultyStatusNotify.classList.toggle("subscribed", subscribed);
  facultyStatusNotify.setAttribute(
    "aria-label",
    subscribed
      ? "Stop receiving notifications for this faculty member"
      : "Receive notifications when this faculty member's status changes",
  );
  const label = facultyStatusNotify.querySelector("span");
  if (label) label.textContent = subscribed ? "Notifications on" : "Notify me";
}

async function loadSubscriptionState() {
  if (!facultyStatusNotify || !facultyId) return;
  try {
    const response = await fetch(
      `/student/api/faculty/${encodeURIComponent(facultyId)}/notification-subscription/`,
      { cache: "no-store" },
    );
    const data = await readApiResponse(response, "Unable to load notification preference.");
    if (response.ok) updateFacultyStatusSubscriptionButton(Boolean(data.subscribed));
  } catch (error) {
    // The default server-rendered button remains usable if this request fails.
  }
}

if (facultyStatusNotify) {
  facultyStatusNotify.addEventListener("click", async () => {
    const subscribed = facultyStatusNotify.dataset.subscribed === "true";
    facultyStatusNotify.disabled = true;
    studentFeedback?.showLoading(subscribed ? "Turning off notifications..." : "Enabling notifications...");
    try {
      const response = await fetch(
        `/student/api/faculty/${encodeURIComponent(facultyId)}/notification-subscription/`,
        {
          method: subscribed ? "DELETE" : "POST",
          headers: { "X-CSRFToken": getCsrfToken() },
        },
      );
      const data = await readApiResponse(response, "Unable to update notification preference.");
      if (!response.ok) throw new Error(data.error || "Unable to update notification preference.");
      updateFacultyStatusSubscriptionButton(data.subscribed);
      studentFeedback?.showToast(
        data.subscribed ? "Notifications enabled." : "Notifications disabled.",
      );
    } catch (error) {
      studentFeedback?.showToast(error.message, true);
    } finally {
      studentFeedback?.hideLoading();
      facultyStatusNotify.disabled = false;
    }
  });
}

function updateFacultyFavoriteButton(favorited) {
  if (!facultyFavorite) return;
  facultyFavorite.dataset.favorited = String(favorited);
  facultyFavorite.classList.toggle("favorited", favorited);
  facultyFavorite.setAttribute("aria-label", favorited ? "Remove faculty member from favorites" : "Add faculty member to favorites");
  const label = facultyFavorite.querySelector("span");
  if (label) label.textContent = favorited ? "Favorited" : "Favorite";
}

if (facultyFavorite) {
  facultyFavorite.addEventListener("click", async () => {
    const favorited = facultyFavorite.dataset.favorited === "true";
    facultyFavorite.disabled = true;
    studentFeedback?.showLoading(favorited ? "Removing favorite..." : "Saving favorite...");
    try {
      const response = await fetch(`/student/api/faculty/${encodeURIComponent(facultyId)}/favorite/`, {
        method: favorited ? "DELETE" : "POST",
        headers: { "X-CSRFToken": getCsrfToken() },
      });
      const data = await readApiResponse(response, "Unable to update favorite faculty.");
      if (!response.ok) throw new Error(data.error || "Unable to update favorite faculty.");
      updateFacultyFavoriteButton(Boolean(data.favorited));
      studentFeedback?.showToast(data.favorited ? "Faculty member added to favorites." : "Faculty member removed from favorites.");
    } catch (error) {
      studentFeedback?.showToast(error.message, true);
    } finally {
      facultyFavorite.disabled = false;
      studentFeedback?.hideLoading();
    }
  });
}

function ordinal(value) {
  const number = Number(value);
  const suffix =
    number % 10 === 1 && number % 100 !== 11
      ? "st"
      : number % 10 === 2 && number % 100 !== 12
        ? "nd"
        : number % 10 === 3 && number % 100 !== 13
          ? "rd"
          : "th";
  return `${number}${suffix}`;
}

function renderWalkInState(data) {
  if (data.college_closed) {
    isCollegeClosed = true;
    closureReason = data.closure_reason || "This college is currently closed.";
    applyClosureLockdown();
    updateConsultationBookingAvailability();
  }
  activeQueue = data.queue;
  facultyStatus = data.faculty_status || "";
  updateConsultationBookingAvailability();
  if (queueFacultyName) queueFacultyName.textContent = data.faculty_name;
  if (queueFacultyStatus) {
    const statusLabels = {
      not_set: "not set (default status)",
      available: "available",
      busy: "busy",
      virtual_only: "virtual only",
      on_leave: "on leave",
      unavailable: "unavailable",
    };
    queueFacultyStatus.textContent =
      statusLabels[data.faculty_status] ||
      data.faculty_status ||
      "status unavailable";
    const statusClasses = {
      not_set: "not-set",
      available: "available",
      busy: "busy",
      virtual_only: "virtual",
      on_leave: "on-leave",
      unavailable: "unavailable",
    };
    queueFacultyStatus.className = `status-${statusClasses[data.faculty_status] || "offline"}`;
  }

  if (activeQueue) {
    queueInitialState?.classList.add("hidden");
    queueActiveState?.classList.remove("hidden");
    // Keep the faculty notification visible while the student is in the active queue state.
    queueActiveState?.classList.toggle(
      "is-called",
      activeQueue.status === "called",
    );
    if (queuePosition)
      queuePosition.textContent = ordinal(activeQueue.position);
    if (queueMessage) {
      const isCalled = activeQueue.status === "called";
      queueMessage.textContent = isCalled
        ? "You are being called now. Please enter the faculty office."
        : "You are in the walk-in queue. Please wait for the faculty notification.";
      queueMessage.classList.toggle("is-called", isCalled);
      queueMessage.classList.toggle("is-waiting", !isCalled);
    }
    return;
  }

  queueInitialState?.classList.remove("hidden");
  queueActiveState?.classList.add("hidden");
  queueActiveState?.classList.remove("is-called");
  if (joinQueueBtn) {
    if (data.walk_in_banned_until) {
      joinQueueBtn.classList.add("faculty-unavailable");
      joinQueueBtn.disabled = true;
      joinQueueBtn.textContent = "Walk-in Cooldown Active";
    } else {
      const facultyAvailable = data.faculty_status === "available";
      const walkInsUnavailable =
        !facultyAvailable || !data.walk_ins_enabled;
      joinQueueBtn.classList.toggle("faculty-unavailable", walkInsUnavailable);
      joinQueueBtn.disabled = walkInsUnavailable;
      joinQueueBtn.textContent = facultyAvailable && data.walk_ins_enabled
        ? "Join Walk-in Queue"
        : "Walk-ins Unavailable";
    }
  }
  if (walkInNote) {
    walkInNote.textContent = data.walk_in_banned_until
      ? "Walk-in access is temporarily unavailable after three cancellations. Please try again after one hour."
      : data.faculty_status !== "available"
      ? "Walk-ins are available only when the faculty status is Available."
      : data.walk_ins_enabled
        ? "This faculty is currently accepting walk-ins."
        : "The faculty member is not accepting new walk-in students.";
    walkInNote.classList.remove("hidden");
  }
  if (queueMessage) {
    queueMessage.textContent = "";
    queueMessage.classList.remove("is-called", "is-waiting");
  }
}

async function loadWalkInStatus() {
  if (!facultyId) {
    if (joinQueueBtn) {
      joinQueueBtn.disabled = true;
      joinQueueBtn.classList.add("faculty-unavailable");
      joinQueueBtn.textContent = "Faculty Unavailable";
    }
    if (queueMessage)
      queueMessage.textContent =
        "Select a faculty member to join a walk-in queue.";
    return;
  }
  try {
    const response = await fetch(
      `/student/api/walk-ins/status/?faculty_id=${encodeURIComponent(facultyId)}`,
    );
    const data = await readApiResponse(response, "Unable to check walk-in availability.");
    if (!response.ok)
      throw new Error(data.error || "Unable to check walk-in availability.");
    renderWalkInState(data);
  } catch (error) {
    if (joinQueueBtn) {
      joinQueueBtn.disabled = true;
      joinQueueBtn.classList.add("faculty-unavailable");
    }
    if (queueMessage) queueMessage.textContent = error.message;
  }
}

const facultySchedule = {
  name: selectedFacultyName?.textContent || "Faculty Schedule",
  schedule: [],
};

let initialScheduleLoad = true;
async function loadFacultySchedule() {
  if (!facultyId) {
    renderCalendar();
    return;
  }

  const initial = initialScheduleLoad;
  initialScheduleLoad = false;
  const finishCalendar = initial ? window.pageInitialLoading?.(document.querySelector('.calendar-wrapper'), 'schedule', 'calendar') : null;
  const finishActivities = initial ? window.pageInitialLoading?.(document.querySelector('.legend-card'), 'activities', 'queue') : null;
  try {
    const response = await fetch(
      `/student/api/schedule-events/?faculty_id=${encodeURIComponent(facultyId)}`,
      { cache: "no-store" },
    );
    const data = await readApiResponse(response, "Unable to load schedule.");
    if (!response.ok) throw new Error(data.error || "Unable to load schedule.");

    facultySchedule.schedule = window.FacSyncCalendar.buildSchedule(data.events || []);
    renderCalendar();
  } catch (error) {
    console.error("Failed to load faculty schedule", error);
    if (initial) {
      const message = document.createElement('p');
      message.setAttribute('role', 'status');
      message.textContent = 'Unable to load schedule. Please refresh the page to try again.';
      calendarGrid.replaceChildren(message);
    }
  } finally {
    finishCalendar?.();
    finishActivities?.();
  }
}

let activeEventContext = null;

function formatEventTime(eventData) {
  if (!eventData.startTime && !eventData.endTime) return "All day";
  const formatTime = window.FacSyncCalendar.formatTime;
  const startTime = formatTime(eventData.startTime);
  const endTime = formatTime(eventData.endTime);
  return `${startTime}${endTime ? ` - ${endTime}` : ""}`;
}

function escapeHtml(value) {
  return String(value || "").replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "'": "&#39;",
    '"': "&quot;",
  })[character]);
}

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
        <span>${escapeHtml(eventData.title)}</span>
        <span class="details-item-type type-${escapeHtml(eventData.type || "busy")}">${escapeHtml(eventData.type || "busy")}</span>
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

function openEventModal(eventData, dateKey) {
  const modal = document.getElementById("eventDetailModal");
  const titleEl = document.getElementById("eventDetailTitle");
  const typeEl = document.getElementById("eventDetailType");
  const timeEl = document.getElementById("eventDetailTime");
  const descriptionEl = document.getElementById("eventDetailDescription");

  if (!modal || !titleEl || !typeEl || !timeEl || !descriptionEl) return;

  activeEventContext = { dateKey, eventData };
  titleEl.textContent = eventData.title;
  typeEl.textContent = eventData.type || "busy";
  typeEl.className = `event-detail-type type-${eventData.type || "busy"}`;
  timeEl.textContent = formatEventTime(eventData);
  descriptionEl.textContent =
    (eventData.displayDescription ?? eventData.description) || "No description provided.";
  if (eventData.isConsultation) {
    descriptionEl.classList.add("consultation-note");
    descriptionEl.setAttribute("data-note-clamp", "");
    window.FacSyncConsultationNotes?.refresh(descriptionEl);
  } else {
    window.FacSyncConsultationNotes?.clearClamp(descriptionEl);
  }
  modal.classList.remove("hidden");
}

function renderCalendar() {
  const selectedFaculty = facultySchedule;
  calendarGrid.innerHTML = "";
  legendList.innerHTML = "";
  selectedFacultyName.textContent = selectedFaculty.name;

  // Walk-in availability is loaded from the faculty's persisted setting.
  if (joinQueueBtn) {
    joinQueueBtn.disabled = true;
    joinQueueBtn.textContent = "Checking Walk-ins...";
  }

  let daysToRender;
  const today = new Date();
  const year = today.getFullYear();
  const monthIndex = today.getMonth();
  const monthName = today.toLocaleDateString("en-US", { month: "short" });
  const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();
  const firstDayOfMonth = new Date(year, monthIndex, 1).getDay();
  const monthNumber = String(monthIndex + 1).padStart(2, "0");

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

    // Keep the student daily schedule aligned with the faculty 6 AM–6 PM window.
    for (let i = dayStartHour; i <= dayEndHour; i++) {
      const timeLabel = document.createElement("div");
      timeLabel.className = "time-label";
      timeLabel.textContent =
        i > 12 ? `${i - 12}:00 PM` : i === 12 ? "12:00 PM" : `${i}:00 AM`;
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
    const dayEntry = selectedFaculty.schedule.find(
      (entry) => entry.date === dateKey,
    );

    if (dayEntry) {
      const visibleDayEvents = dayEntry.events.filter((event) => {
        if (!event.startTime || !event.endTime) return true;
        const [startHour, startMinute] = event.startTime.split(":").map(Number);
        const [endHour, endMinute] = event.endTime.split(":").map(Number);
        return (
          endHour * 60 + endMinute > dayStartHour * 60 &&
          startHour * 60 + startMinute < dayEndHour * 60
        );
      });
      const visibleEvents = visibleDayEvents.slice(0, 2);
      const overflowEvents = visibleDayEvents.slice(2);

      visibleEvents.forEach((event) => {
        const item = document.createElement("div");
        item.className = "slot-item";
        item.classList.add(`slot-type-${event.type || "busy"}`);
        item.innerHTML = `<strong>${escapeHtml(event.title)}</strong>${formatEventTime(event)}`;
        item.addEventListener("click", () => openEventModal(event, dateKey));

        if (!event.startTime || !event.endTime) {
          item.classList.add("all-day-item");
          dayContent.appendChild(item);
          const legendItem = document.createElement("li");
          legendItem.textContent = window.FacSyncCalendar.activityLabel(event, monthName, day);
          legendList.appendChild(legendItem);
          return;
        }

        const [startHour, startMinute] = event.startTime.split(":").map(Number);
        const [endHour, endMinute] = event.endTime.split(":").map(Number);
        const eventStartMinutes = startHour * 60 + startMinute;
        const eventEndMinutes = endHour * 60 + endMinute;
        const visibleStartMinutes = Math.max(
          eventStartMinutes,
          dayStartHour * 60,
        );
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

      if (overflowEvents.length > 0) {
        const overflowBtn = document.createElement("button");
        overflowBtn.className = "overflow-pill";
        overflowBtn.type = "button";
        overflowBtn.textContent = `+${overflowEvents.length} more`;
        overflowBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          openDayScheduleModal(dateKey, `${monthName} ${day}`, dayEntry.events);
        });
        dayContent.appendChild(overflowBtn);
      }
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
      const dayOfWeek = date.toLocaleDateString("en-US", { weekday: "short" });
      header.textContent = `${dayOfWeek} ${day}`;
      column.appendChild(header);

      const body = document.createElement("div");
      body.className = "day-body";

      const dateKey = `${year}-${monthNumber}-${String(day).padStart(2, "0")}`;
      const dayEntry = selectedFaculty.schedule.find(
        (entry) => entry.date === dateKey,
      );
      if (dayEntry) {
        const visibleEvents = dayEntry.events.slice(0, 2);
        const overflowEvents = dayEntry.events.slice(2);

        visibleEvents.forEach((event) => {
          const item = document.createElement("div");
          item.className = "slot-item";
          item.classList.add(`slot-type-${event.type || "busy"}`);
          item.innerHTML = `<strong>${escapeHtml(event.title)}</strong>${formatEventTime(event)}`;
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

// Modal functionality
const consultationModal = document.getElementById("consultationModal");
const eventDetailModal = document.getElementById("eventDetailModal");
const dayScheduleModal = document.getElementById("dayScheduleModal");
const dayScheduleCloseBtns = document.querySelectorAll(
  "[data-close-modal='dayScheduleModal']",
);
const openModalBtn = document.getElementById("book-consultation-btn");
const closeModalBtn = document.querySelector(
  "#consultationModal .modal-close-btn",
);
const consultationForm = document.getElementById("consultationForm");
const myConsultationsBtn = document.getElementById("my-consultations-btn");
const detailCloseBtns = document.querySelectorAll(
  "[data-close-modal='eventDetailModal']",
);

if (myConsultationsBtn) {
  myConsultationsBtn.addEventListener("click", () => {
    // Use Django's resolved URL so this works from any student page.
    window.location.href =
      myConsultationsBtn.dataset.consultationsUrl ||
      "/student/consultation-requests/";
  });
}

if (joinQueueBtn) {
  joinQueueBtn.addEventListener("click", async () => {
    joinQueueBtn.disabled = true;
    if (queueMessage) queueMessage.textContent = "Joining walk-in queue...";
    studentFeedback?.showLoading("Joining walk-in queue...");
    try {
      const response = await fetch("/student/api/walk-ins/join/", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ faculty_id: facultyId }),
      });
      const data = await readApiResponse(response, "Unable to join the walk-in queue.");
      if (!response.ok)
        throw new Error(data.error || "Unable to join the walk-in queue.");
      await loadWalkInStatus();
      studentFeedback?.showToast("You joined the walk-in queue successfully.");
    } catch (error) {
      if (queueMessage) queueMessage.textContent = error.message;
      await loadWalkInStatus();
      studentFeedback?.showToast(error.message, true);
    } finally {
      studentFeedback?.hideLoading();
    }
  });
}

if (cancelQueueBtn) {
  cancelQueueBtn.addEventListener("click", async () => {
    if (!activeQueue) return;
    cancelQueueBtn.disabled = true;
    studentFeedback?.showLoading("Leaving walk-in queue...");
    try {
      const response = await fetch(
        `/faculty/api/walk-ins/${encodeURIComponent(activeQueue.queue_id)}/`,
        {
          method: "POST",
          headers: {
            "X-CSRFToken": getCsrfToken(),
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ action: "cancel" }),
        },
      );
      const data = await readApiResponse(response, "Unable to leave the queue.");
      if (!response.ok)
        throw new Error(data.error || "Unable to leave the queue.");
      await loadWalkInStatus();
      studentFeedback?.showToast("You left the walk-in queue successfully.");
    } catch (error) {
      if (queueMessage) queueMessage.textContent = error.message;
      studentFeedback?.showToast(error.message, true);
    } finally {
      studentFeedback?.hideLoading();
      cancelQueueBtn.disabled = false;
    }
  });
}

if (openModalBtn) {
  openModalBtn.addEventListener("click", () => {
    if (facultyStatus === "on_leave" || isCollegeClosed) return;
    consultationModal.classList.remove("hidden");
  });
}

closeModalBtn.addEventListener("click", () => {
  consultationModal.classList.add("hidden");
});

consultationModal.addEventListener("click", (e) => {
  if (e.target === consultationModal) {
    consultationModal.classList.add("hidden");
  }
});

if (eventDetailModal) {
  eventDetailModal.addEventListener("click", (e) => {
    if (e.target === eventDetailModal) {
      eventDetailModal.classList.add("hidden");
    }
  });
}

if (dayScheduleModal) {
  dayScheduleModal.addEventListener("click", (e) => {
    if (e.target === dayScheduleModal) {
      dayScheduleModal.classList.add("hidden");
    }
  });
}

dayScheduleCloseBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    if (dayScheduleModal) dayScheduleModal.classList.add("hidden");
  });
});

detailCloseBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    if (eventDetailModal) eventDetailModal.classList.add("hidden");
  });
});

if (consultationForm) {
  let submittingConsultation = false;
  consultationForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (submittingConsultation) return;
    submittingConsultation = true;
    const submitButton = consultationForm.querySelector(
      'button[type="submit"]',
    );
    if (submitButton) submitButton.disabled = true;
    studentFeedback?.showLoading("Sending consultation request...");

    try {
      // Save the request before closing the modal so it appears in My Consultations.
      const response = await fetch("/student/api/consultation-requests/", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          faculty_id: facultyId,
          date: document.getElementById("dateSelect").value,
          start_time: document.getElementById("startTimeSelect").value,
          end_time: document.getElementById("endTimeSelect").value,
          consultation_type: document.getElementById("consultationTypeSelect").value,
          agenda: document.getElementById("agendaSelect").value,
          message: document.getElementById("message").value,
        }),
      });
      const data = await readApiResponse(response, "Unable to book the consultation.");
      if (!response.ok)
        throw new Error(data.error || "Unable to book the consultation.");
      consultationModal.classList.add("hidden");
      consultationForm.reset();
      studentFeedback?.showToast("Consultation request sent successfully.");
    } catch (error) {
      studentFeedback?.showToast(error.message, true);
    } finally {
      submittingConsultation = false;
      studentFeedback?.hideLoading();
      if (submitButton) submitButton.disabled = false;
    }
  });
}

if (viewControls) {
  const viewButtons = viewControls.querySelectorAll(".view-btn");
  viewButtons.forEach((button) => {
    button.addEventListener("click", () => {
      viewControls.querySelector(".active").classList.remove("active");
      button.classList.add("active");
      currentView = button.dataset.view;
      renderCalendar();
    });
  });
}

renderCalendar();
loadFacultySchedule();
loadSubscriptionState();
if (facultyId) {
  window.setInterval(loadFacultySchedule, 10000);
}
applyClosureLockdown();
updateConsultationBookingAvailability();
if (facultyId) {
  loadWalkInStatus();
  window.setInterval(loadWalkInStatus, 10000);
}

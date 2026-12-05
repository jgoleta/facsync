const collegeFilter = document.getElementById("collegeFilter");
const unitTypeFilter = document.getElementById("unitTypeFilter");
const availableToggle = document.getElementById("availableToggle");
const searchInput = document.getElementById("searchInput");
const facultyGrid = document.getElementById("facultyGrid");
const facultyPagination = document.getElementById("facultyPagination");
const statusBanner = document.getElementById("collegeStatusBanner");
const studentFeedback = window.studentFeedback;

let closedColleges = {};

function loadClosedCollegesFromDOM() {
  const dataElement = document.getElementById("closed-colleges");
  if (!dataElement) return;
  try {
    closedColleges = JSON.parse(dataElement.textContent || "{}");
  } catch (error) {
    closedColleges = {};
  }
}

let cards = [];
let currentPage = 1;
const CARDS_PER_PAGE = 12;

function parseISOToDisplay(iso) {
  try {
    return new Date(iso).toLocaleString();
  } catch (e) {
    return iso;
  }
}

function escapeHtml(value) {
  return String(value || "").replace(
    /[&<>'"]/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        "'": "&#39;",
        '"': "&quot;",
      })[character],
  );
}

function getInitials(name) {
  return String(name || "F")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join("");
}

function getStatusLabel(status) {
  return {
    available: "Available",
    busy: "Busy",
    virtual_only: "Virtual only",
    on_leave: "On leave",
    unavailable: "Unavailable",
  }[status] || "Status Not Set";
}

function populateColleges() {
  const selectedCollege = collegeFilter.value;
  const selectedUnitType = unitTypeFilter?.value || "all";
  const colleges = Array.from(
    new Set(
      cards
        .filter((card) => {
          const unitType = card.dataset.unitType || "college";
          return selectedUnitType === "all" || unitType === selectedUnitType;
        })
        .map((card) => card.dataset.college),
    ),
  ).sort();
  // clear existing except the 'all' option
  Array.from(collegeFilter.options)
    .slice(1)
    .forEach((o) => o.remove());
  colleges.forEach((d) => {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = d;
    collegeFilter.appendChild(opt);
  });

  // Preserve the student's active filter across the periodic status refresh.
  // If that unit disappeared, fall back to the safe, unfiltered view.
  collegeFilter.value = colleges.includes(selectedCollege) ? selectedCollege : "all";
}

function renderCollegeStatus() {
  const selectedCollege = collegeFilter.value;
  if (statusBanner && selectedCollege !== "all") {
    if (closedColleges[selectedCollege]) {
      statusBanner.textContent = closedColleges[selectedCollege];
      statusBanner.className = "college-status-banner closed";
    } else {
      statusBanner.textContent = `The ${selectedCollege} is currently open.`;
      statusBanner.className = "college-status-banner open";
    }
  } else if (statusBanner) {
    statusBanner.className = "hidden";
  }
}

function renderPagination(pageCount) {
  if (!facultyPagination) return;
  facultyPagination.replaceChildren();
  const totalPages = Math.max(1, pageCount);

  const addNavigationButton = (label, page, ariaLabel) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "faculty-page-button faculty-page-navigation";
    button.textContent = label;
    button.setAttribute("aria-label", ariaLabel);
    button.disabled = page < 1 || page > totalPages || totalPages === 1;
    button.addEventListener("click", () => {
      currentPage = page;
      renderCards();
      facultyGrid.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    facultyPagination.appendChild(button);
  };

  addNavigationButton("<", currentPage - 1, "Go to previous faculty page");

  for (let page = 1; page <= totalPages; page += 1) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `faculty-page-button${page === currentPage ? " active" : ""}`;
    button.textContent = String(page);
    button.setAttribute("aria-label", `Go to faculty page ${page}`);
    button.setAttribute("aria-current", page === currentPage ? "page" : "false");
    button.disabled = totalPages === 1;
    button.addEventListener("click", () => {
      currentPage = page;
      renderCards();
      facultyGrid.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    facultyPagination.appendChild(button);
  }

  addNavigationButton(">", currentPage + 1, "Go to next faculty page");
}

function renderCards(resetPage = false) {
  if (resetPage) currentPage = 1;
  const college = collegeFilter.value;
  const unitType = unitTypeFilter?.value || "all";
  const onlyAvailable = availableToggle.checked;
  const q = searchInput.value.trim().toLowerCase();
  renderCollegeStatus();

  const matchingCards = [];
  cards.forEach((card) => {
    const cCollege = card.dataset.college || "";
    const cUnitType = card.dataset.unitType || "college";
    const status = card.dataset.status || "";
    const name = (
      card.querySelector(".card-title")?.textContent || ""
    ).toLowerCase();
    let show = true;
    if (college !== "all" && cCollege !== college) show = false;
    if (unitType !== "all" && cUnitType !== unitType) show = false;
    if (onlyAvailable && status !== "available") show = false;
    if (q && !name.includes(q)) show = false;

    // If a college is selected and it's closed, don't show any faculty from it.
    if (college !== "all" && closedColleges[college]) {
      show = false;
    }

    if (show) matchingCards.push(card);
  });

  const pageCount = Math.ceil(matchingCards.length / CARDS_PER_PAGE);
  currentPage = pageCount ? Math.min(currentPage, pageCount) : 1;
  const pageStart = (currentPage - 1) * CARDS_PER_PAGE;
  const pageCards = new Set(matchingCards.slice(pageStart, pageStart + CARDS_PER_PAGE));
  cards.forEach((card) => {
    card.style.display = pageCards.has(card) ? "" : "none";
  });
  renderPagination(pageCount);

  let noResults = facultyGrid.querySelector(".no-results");
  if (matchingCards.length === 0) {
    if (!noResults) {
      noResults = document.createElement("div");
      noResults.className = "no-results";
      facultyGrid.appendChild(noResults);
    }
    noResults.style.display = "block";
    if (college !== "all" && closedColleges[college]) {
      noResults.textContent =
        "Faculty are not shown because this department or office is currently closed.";
    } else {
      noResults.textContent = "No faculty match your filters.";
    }
  } else if (noResults) {
    noResults.style.display = "none";
  }
}

function attachCardHandlers() {
  facultyGrid.querySelectorAll(".btn.join").forEach((b) =>
    b.addEventListener("click", (e) => {
      const id = e.target.dataset.id;
      const card = facultyGrid.querySelector(`.card[data-id="${id}"]`);
      alert(
        `Joining queue for ${card.querySelector(".card-title").textContent}`,
      );
    }),
  );
  facultyGrid.querySelectorAll(".card-notify").forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      const facultyId = button.dataset.id;
      const subscribed = button.dataset.subscribed === "true";
      button.disabled = true;
      studentFeedback?.showLoading(subscribed ? "Turning off notifications..." : "Enabling notifications...");
      try {
        const response = await fetch(
          `/student/api/faculty/${encodeURIComponent(facultyId)}/notification-subscription/`,
          {
            method: subscribed ? "DELETE" : "POST",
            headers: { "X-CSRFToken": getCsrfToken() },
          },
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Unable to update notification preference.");
        setSubscriptionButton(button, data.subscribed);
        studentFeedback?.showToast(
          data.subscribed ? "Notifications enabled." : "Notifications disabled.",
        );
      } catch (error) {
        studentFeedback?.showToast(error.message, true);
      } finally {
        studentFeedback?.hideLoading();
        button.disabled = false;
      }
    });
  });
  facultyGrid.querySelectorAll(".card-favorite").forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      const facultyId = button.dataset.id;
      const favorited = button.dataset.favorited === "true";
      button.disabled = true;
      studentFeedback?.showLoading(favorited ? "Removing favorite..." : "Saving favorite...");
      try {
        const response = await fetch(
          `/student/api/faculty/${encodeURIComponent(facultyId)}/favorite/`,
          { method: favorited ? "DELETE" : "POST", headers: { "X-CSRFToken": getCsrfToken() } },
        );
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "Unable to update favorite faculty.");
        button.dataset.favorited = String(data.favorited);
        button.classList.toggle("favorited", data.favorited);
        button.setAttribute("aria-label", data.favorited ? "Remove faculty member from favorites" : "Add faculty member to favorites");
        button.title = data.favorited ? "Remove from favorites" : "Add to favorites";
        studentFeedback?.showToast(data.favorited ? "Faculty member added to favorites." : "Faculty member removed from favorites.");
      } catch (error) {
        studentFeedback?.showToast(error.message, true);
      } finally {
        button.disabled = false;
        studentFeedback?.hideLoading();
      }
    });
  });
}

function getCsrfToken() {
  const cookie = document.cookie
    .split("; ")
    .find((row) => row.startsWith("csrftoken="));
  return cookie ? decodeURIComponent(cookie.split("=")[1]) : "";
}

function setSubscriptionButton(button, subscribed) {
  button.dataset.subscribed = String(subscribed);
  button.classList.toggle("subscribed", subscribed);
  button.setAttribute(
    "aria-label",
    subscribed
      ? "Stop receiving notifications for this faculty member"
      : "Receive notifications when this faculty member's status changes",
  );
  button.title = subscribed
    ? "Notifications enabled — click to unsubscribe"
    : "Notify me when this faculty member's status changes";
}

function renderFacultyDirectory(hasLoaded = false) {
  const dataElement = document.getElementById("faculty-directory");
  if (!dataElement) return;

  let directory = [];
  try {
    directory = JSON.parse(dataElement.textContent || "[]");
  } catch (error) {
    return;
  }
  // The initial page contains an empty JSON payload while the first API
  // request is pending. Once a response has arrived, an empty directory must
  // clear old cards so stale faculty are not shown.
  if (!directory.length && !hasLoaded) return;

  facultyGrid.innerHTML = directory
    .map(
      (faculty) => `
    <article class="card${faculty.is_college_closed ? " card-closed" : ""}" data-id="${escapeHtml(faculty.faculty_id)}" data-college="${escapeHtml(faculty.college)}" data-unit-type="${escapeHtml(faculty.unit_type || "college")}" data-status="${escapeHtml(faculty.status)}" data-lastupdated="${escapeHtml(faculty.updated_at || "")}">
      <div class="card-left">
        <div class="avatar fs-avatar" aria-hidden="true"><span class="fs-avatar-fallback">${escapeHtml(getInitials(faculty.name))}</span>${faculty.photo_url ? `<img src="${escapeHtml(faculty.photo_url)}" alt="" loading="lazy" referrerpolicy="no-referrer" data-avatar-image>` : ''}</div>
      </div>
      <div class="card-body">
        <button type="button" class="card-favorite${faculty.is_favorite ? " favorited" : ""}" data-id="${escapeHtml(faculty.faculty_id)}" data-favorited="${faculty.is_favorite ? "true" : "false"}" aria-label="${faculty.is_favorite ? "Remove faculty member from favorites" : "Add faculty member to favorites"}" title="${faculty.is_favorite ? "Remove from favorites" : "Add to favorites"}">
          <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z"/></svg>
        </button>
        <div class="card-title">${escapeHtml(faculty.name)}</div>
        <div class="card-sub">${escapeHtml(faculty.college)}</div>
        ${faculty.college_label ? `<div class="card-sub">${escapeHtml(faculty.college_label)}</div>` : ''}
        <button type="button" class="card-notify${faculty.is_subscribed ? " subscribed" : ""}" data-id="${escapeHtml(faculty.faculty_id)}" data-subscribed="${faculty.is_subscribed ? "true" : "false"}" aria-label="${faculty.is_subscribed ? "Stop receiving notifications for this faculty member" : "Receive notifications when this faculty member's status changes"}" title="${faculty.is_subscribed ? "Notifications enabled — click to unsubscribe" : "Notify me when this faculty member's status changes"}">
          <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="M12 22a2 2 0 0 0 2.2-1.7H9.8A2.3 2.3 0 0 0 12 22Zm7-5.4-1.4-1.7V10a5.6 5.6 0 0 0-4.4-5.5V3.8a1.2 1.2 0 1 0-2.4 0v.7A5.6 5.6 0 0 0 6.4 10v4.9L5 16.6v1h14v-1Z"/></svg>
        </button>
         <div class="status-row"><span class="status-badge status-${faculty.status}" aria-hidden="true"></span>
          <span class="status-label">${escapeHtml(getStatusLabel(faculty.status))}</span>
          <span class="status-note">${escapeHtml(faculty.status === "available" && faculty.walk_ins_enabled ? "Accepting walk-ins" : faculty.note || "Walk-ins unavailable")}</span>
        </div>
        <div class="meta">${escapeHtml(faculty.updated_at ? `Last updated: ${parseISOToDisplay(faculty.updated_at)}` : "No recent status update")}</div>
        <div class="card-actions">
          <a class="btn view" href="${escapeHtml(`/student/view-schedule/?faculty_id=${encodeURIComponent(faculty.faculty_id)}`)}">View Schedule</a>
        </div>
      </div>
    </article>
  `,
    )
    .join("");
}

function loadCardsFromDOM() {
  loadClosedCollegesFromDOM();
  renderFacultyDirectory();
  cards = Array.from(facultyGrid.querySelectorAll(".card"));
  cards.forEach((c) => {
    const iso = c.dataset.lastupdated;
    const meta = c.querySelector(".meta");
    if (meta && iso)
      meta.textContent = "Last updated: " + parseISOToDisplay(iso);
  });
  populateColleges();
  attachCardHandlers();
  renderCards();
}

async function refreshFacultyDirectory(refreshStatus = false) {
  try {
    const refreshQuery = refreshStatus ? "?refresh=1" : "";
    const response = await fetch(`/student/api/faculty-statuses/${refreshQuery}`, {
      cache: "no-store",
    });
    const data = await response.json();
    if (!response.ok) return;
    const dataElement = document.getElementById("faculty-directory");
    if (dataElement)
      dataElement.textContent = JSON.stringify(data.faculty || []);
    const closedElement = document.getElementById("closed-colleges");
    if (closedElement)
      closedElement.textContent = JSON.stringify(data.closed_colleges || {});
    // The first response has arrived. Remove the server-rendered loading
    // placeholder even when the directory is intentionally empty.
    facultyGrid.querySelector(".faculty-directory-loading")?.remove();
    loadClosedCollegesFromDOM();
    renderFacultyDirectory(true);
    cards = Array.from(facultyGrid.querySelectorAll(".card"));
    populateColleges();
    attachCardHandlers();
    renderCards();
  } catch (error) {
    // Keep the last known directory visible if a background refresh fails.
  }
}

// Wire up filters
collegeFilter.addEventListener("change", () => renderCards(true));
unitTypeFilter?.addEventListener("change", () => {
  populateColleges();
  renderCards(true);
});
availableToggle.addEventListener("change", () => renderCards(true));
let searchTimer = null;
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => renderCards(true), 200);
});

// Init
loadCardsFromDOM();
// The public dashboard uses server-rendered cards and cannot access the
// student-only faculty status endpoint. Keep background polling for students.
if (!document.body.classList.contains("public-dashboard")) {
  // Load cached statuses first, then refresh them without delaying the cards.
  window.setTimeout(() => refreshFacultyDirectory(false), 0);
  window.setTimeout(() => refreshFacultyDirectory(true), 0);
  window.setInterval(() => refreshFacultyDirectory(true), 10000);
}

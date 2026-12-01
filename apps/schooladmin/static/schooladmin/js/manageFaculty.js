document.addEventListener("DOMContentLoaded", () => {
  const collegeFilter = document.getElementById("collegeFilter");
  const facultyModal = document.getElementById("facultyModal");
  const facultyForm = document.getElementById("facultyForm");
  const loadingModal = document.getElementById("managementLoading");
  const removeModal = document.getElementById("removeFacultyConfirmModal");
  const removeFacultyName = document.getElementById("removeFacultyName");
  let pendingRemoveForm = null;

  function setLoading(isLoading, message = "Processing request...") {
    loadingModal?.classList.toggle("show", isLoading);
    document.body.setAttribute("aria-busy", isLoading ? "true" : "false");
  }

  const editModal = document.getElementById("facultyEditModal");
  const editForm = document.getElementById("facultyEditForm");
  const editError = document.getElementById("facultyEditError");
  let editUrl = null;
  const closeEdit = () => editModal?.classList.add("hidden");
  const editLevel = document.getElementById("facultyEditLevel");
  const editDepartment = document.getElementById("facultyEditDepartment");
  function updateEditDepartments(selected = "") {
    const level = editLevel.value;
    [...editDepartment.options].forEach((option) => {
      option.hidden = Boolean(option.value && level) && !(option.dataset.levels || '').split(',').includes(level);
    });
    editDepartment.value = selected && [...editDepartment.options].some(option => option.value === selected && !option.hidden) ? selected : '';
  }
  document.querySelectorAll(".btn-edit-faculty").forEach((button) => {
    button.addEventListener("click", () => {
      editUrl = button.dataset.editUrl;
      editForm.reset();
      editForm.elements.faculty_id.value = button.dataset.facultyId || "";
      editForm.elements.first_name.value = button.dataset.firstName || "";
      editForm.elements.last_name.value = button.dataset.lastName || "";
      editForm.elements.email.value = button.dataset.email || "";
      const departmentLevels = (button.dataset.departmentLevels || '').split(',').filter(Boolean);
      editLevel.value = departmentLevels.find(level => [...editLevel.options].some(option => option.value === level))
        || editLevel.options[0]?.value || "";
      updateEditDepartments(button.dataset.department || "");
      const departmentLocked = button.dataset.departmentLocked === "true";
      editDepartment.disabled = departmentLocked;
      editDepartment.title = departmentLocked ? "Department cannot be changed while this account has another admin role." : "";
      editError.hidden = true;
      editModal?.classList.remove("hidden");
    });
  });
  document.querySelectorAll("[data-close-faculty-edit]").forEach((button) => button.addEventListener("click", closeEdit));
  editLevel?.addEventListener("change", () => updateEditDepartments(editDepartment.value));
  editModal?.addEventListener("click", (event) => { if (event.target === editModal) closeEdit(); });
  editForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = editForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    setLoading(true, "Saving faculty changes...");
    try {
      const response = await fetch(editUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {Accept: "application/json", "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": SchoolAdminManagement.getCsrfToken()},
        body: new FormData(editForm),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.success) {
        const errors = Object.values(data.errors || {}).flat().map((item) => item.message).join(" ");
        throw new Error(errors || data.error || "Unable to save faculty changes.");
      }
      closeEdit();
      SchoolAdminManagement.showToast(data.message || "Faculty account updated.");
      window.setTimeout(() => window.location.reload(), 700);
    } catch (error) {
      setLoading(false);
      editError.textContent = error.message;
      editError.hidden = false;
      submit.disabled = false;
    }
  });

  function filterSection(section, selectedCollege) {
    const rows = [...section.querySelectorAll(".faculty-row")];
    const normalizedCollege = selectedCollege.toLowerCase();
    let visibleCount = 0;
    rows.forEach((row) => {
      const visible =
        normalizedCollege === "all" ||
        (row.dataset.college || "").toLowerCase() === normalizedCollege;
      row.classList.toggle("hidden", !visible);
      if (visible) visibleCount += 1;
    });
    section.querySelector(".filter-empty")?.classList.toggle("hidden", visibleCount > 0);
    return visibleCount;
  }

  function applyCollegeFilter() {
    const college = collegeFilter?.value || "all";
    document.querySelectorAll("[data-faculty-section]").forEach((section) => {
      filterSection(section, college);
    });
  }

  collegeFilter?.addEventListener("change", applyCollegeFilter);
  applyCollegeFilter();

  function closeFacultyModal() {
    facultyModal?.classList.add("hidden");
    facultyForm?.reset();
  }

  document.getElementById("addFacultyBtn")?.addEventListener("click", () => {
    facultyModal?.classList.remove("hidden");
  });
  document.getElementById("closeFacultyModal")?.addEventListener("click", closeFacultyModal);
  document.getElementById("cancelFacultyInvite")?.addEventListener("click", closeFacultyModal);
  facultyModal?.addEventListener("click", (event) => {
    if (event.target === facultyModal) closeFacultyModal();
  });

  facultyForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitButton = facultyForm.querySelector('button[type="submit"]');
    if (submitButton) submitButton.disabled = true;
    setLoading(true, "Sending faculty invitation...");
    try {
      const response = await fetch(facultyForm.action, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "X-Requested-With": "XMLHttpRequest",
          "X-CSRFToken": SchoolAdminManagement.getCsrfToken(),
        },
        body: new FormData(facultyForm),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.success) {
        throw new Error(data.error || "Unable to create the faculty invitation.");
      }
      closeFacultyModal();
      SchoolAdminManagement.showToast(data.message || "Faculty invitation created.");
      window.setTimeout(() => window.location.reload(), 1100);
    } catch (error) {
      setLoading(false);
      SchoolAdminManagement.showToast(error.message || "Unable to create the faculty invitation.", true);
      if (submitButton) submitButton.disabled = false;
    }
  });

  function closeRemoveModal() {
    removeModal?.classList.add("hidden");
    pendingRemoveForm = null;
  }

  document.querySelectorAll(".remove-faculty-trigger").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.preventDefault();
      pendingRemoveForm = button.closest(".remove-faculty-form");
      if (removeFacultyName) {
        removeFacultyName.textContent =
          button.dataset.facultyName || "this faculty member";
      }
      removeModal?.classList.remove("hidden");
    });
  });
  document.getElementById("closeRemoveFacultyConfirm")?.addEventListener("click", closeRemoveModal);
  document.getElementById("cancelRemoveFaculty")?.addEventListener("click", closeRemoveModal);
  removeModal?.addEventListener("click", (event) => {
    if (event.target === removeModal) closeRemoveModal();
  });
  document.getElementById("confirmRemoveFaculty")?.addEventListener("click", () => {
    if (!pendingRemoveForm) return;
    const form = pendingRemoveForm;
    closeRemoveModal();
    form.requestSubmit();
  });

  document.querySelectorAll(".crud-action-form").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.dataset.processing === "true") return;
      form.dataset.processing = "true";
      const button = form.querySelector('button[type="submit"]');
      const token = form.querySelector('input[name="csrfmiddlewaretoken"]');
      if (button) button.disabled = true;
      setLoading(true, "Updating faculty account...");
      try {
        const response = await fetch(form.action, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            Accept: "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": token?.value || SchoolAdminManagement.getCsrfToken(),
          },
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) {
          throw new Error(data.error || "Unable to complete the request.");
        }
        SchoolAdminManagement.showToast(data.message || "Request completed successfully.");
        window.setTimeout(() => window.location.reload(), 1100);
      } catch (error) {
        setLoading(false);
        SchoolAdminManagement.showToast(error.message || "Unable to complete the request.", true);
        form.dataset.processing = "false";
        if (button) button.disabled = false;
      }
    });
  });
});

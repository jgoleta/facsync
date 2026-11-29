document.addEventListener("DOMContentLoaded", function () {
  const editModal = document.getElementById("editStudentSAModal");
  const editForm = document.getElementById("editStudentSAForm");
  const editError = document.getElementById("editStudentSAError");
  const editLevel = document.getElementById("editStudentLevel");
  const editYear = document.getElementById("editStudentYear");
  const editDepartment = document.getElementById("editStudentDepartment");
  const loadingOverlay = document.getElementById("loadingOverlay");
  const yearChoices = JSON.parse(document.getElementById("student-edit-year-choices")?.textContent || "{}");
  let editUrl = null;

  function updateEditYears(selected = "") {
    const choices = yearChoices[editLevel.value] || [];
    editYear.replaceChildren(new Option("Select grade / year", ""));
    choices.forEach(([value, label]) => editYear.add(new Option(label, value)));
    editYear.value = choices.some(([value]) => value === selected) ? selected : "";
  }

  function updateEditDepartments(selected = "") {
    const level = editLevel.value;
    const requiresDepartment = Boolean(level);
    let matchingCount = 0;
    let selectedStillValid = selected === "";
    [...editDepartment.options].forEach((option) => {
      if (!option.value) {
        option.hidden = false;
        return;
      }
      const levels = (option.dataset.levels || "").split(",").filter(Boolean);
      const visible = requiresDepartment && levels.includes(level);
      option.hidden = !visible;
      if (visible) matchingCount += 1;
      if (option.value === selected && visible) selectedStillValid = true;
    });
    editDepartment.disabled = !requiresDepartment || matchingCount === 0;
    editDepartment.required = matchingCount > 0;
    editDepartment.value = selectedStillValid ? selected : "";
  }

  function showEditError(data) {
    const messages = [];
    Object.values(data.errors || {}).forEach((items) => items.forEach((item) => messages.push(item.message)));
    editError.textContent = messages.join(" ") || data.error || "Unable to save this student.";
    editError.hidden = false;
  }

  document.querySelectorAll(".btn-edit-student").forEach((button) => {
    button.addEventListener("click", () => {
      editUrl = button.dataset.editUrl;
      editForm.reset();
      editForm.elements.first_name.value = button.dataset.firstName || "";
      editForm.elements.last_name.value = button.dataset.lastName || "";
      editForm.elements.email.value = button.dataset.email || "";
      editForm.elements.student_id.value = button.dataset.studentId || "";
      editLevel.value = button.dataset.level || "";
      updateEditYears(button.dataset.year || "");
      updateEditDepartments(button.dataset.department || "");
      editError.hidden = true;
      editModal.classList.remove("hidden");
    });
  });

  editLevel?.addEventListener("change", () => {
    updateEditYears();
    updateEditDepartments();
  });
  document.getElementById("closeEditStudentSA")?.addEventListener("click", () => editModal.classList.add("hidden"));
  document.getElementById("cancelEditStudentSA")?.addEventListener("click", () => editModal.classList.add("hidden"));
  editForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const saveButton = document.getElementById("saveEditStudentSA");
    saveButton.disabled = true;
    editError.hidden = true;
    loadingOverlay?.classList.add("show");
    try {
      const response = await fetch(editUrl, {
        method: "POST",
        headers: {"X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value, "X-Requested-With": "XMLHttpRequest"},
        body: new FormData(editForm),
      });
      const data = await response.json();
      if (!response.ok || !data.success) throw data;
      sessionStorage.setItem("pendingToastMessage", data.message);
      window.location.reload();
    } catch (error) {
      loadingOverlay?.classList.remove("show");
      showEditError(error);
      saveButton.disabled = false;
    }
  });

  const modal = document.getElementById("removeStudentSAModal");
  const nameEl = document.getElementById("removeStudentSAName");
  let removeUrl = null;
  let action = "deactivate";
  let processing = false;

  document.querySelectorAll(".btn-remove-trigger-student").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (processing) return;
      removeUrl = btn.dataset.removeUrl;
      action = btn.dataset.action;
      document.getElementById("studentAccessTitle").textContent = action === "reactivate" ? "Reactivate Student" : action === "delete" ? "Remove Student" : "Deactivate Student";
      document.getElementById("studentAccessWarning").textContent = action === "reactivate" ? "Restore access for " : action === "delete" ? "This permanently removes the student account and cannot be undone. Remove " : `${btn.dataset.historyCount} consultation record(s) will be preserved. Login and booking access will be removed. Deactivate `;
      nameEl.textContent = btn.dataset.studentName || "this student";
      modal.classList.remove("hidden");
    });
  });

  document
    .getElementById("closeRemoveStudentSA")
    ?.addEventListener("click", () => modal.classList.add("hidden"));
  document
    .getElementById("cancelRemoveStudentSA")
    ?.addEventListener("click", () => modal.classList.add("hidden"));

  document
    .getElementById("confirmRemoveStudentSA")
    ?.addEventListener("click", async () => {
      if (!removeUrl || processing) return;
      processing = true;
      document.getElementById("confirmRemoveStudentSA").disabled = true;
      const overlay = document.getElementById("loadingOverlay");
      const csrfToken = document.querySelector(
        "[name=csrfmiddlewaretoken]",
      ).value;
      modal.classList.add("hidden");
      if (overlay) overlay.classList.add("show");

      try {
        const response = await fetch(removeUrl, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
          body: new URLSearchParams({action}),
        });
        const data = await response.json();
        if (!data.success) {
          if (overlay) overlay.classList.remove("show");
          processing = false; document.getElementById("confirmRemoveStudentSA").disabled = false;
          SchoolAdminManagement.showToast(data.error || "Something went wrong.", true);
          return;
        }
        sessionStorage.setItem("pendingToastMessage", data.message);
        window.location.reload();
      } catch (err) {
        if (overlay) overlay.classList.remove("show");
          processing = false; document.getElementById("confirmRemoveStudentSA").disabled = false;
        SchoolAdminManagement.showToast("Something went wrong.", true);
      }
    });

  const pendingMessage = sessionStorage.getItem("pendingToastMessage");
  if (pendingMessage) {
    SchoolAdminManagement.showToast(pendingMessage, false);
    sessionStorage.removeItem("pendingToastMessage");
  }
});

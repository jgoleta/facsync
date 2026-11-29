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
  let editSnapshot = null;
  let reviewToken = null;
  let editing = false;
  const editFields = document.getElementById('editStudentSAFields');
  const editReview = document.getElementById('editStudentSAReview');
  const editBack = document.getElementById('backEditStudentSA');
  function updateCollege() {
    document.getElementById('editStudentCollege').textContent = editDepartment.selectedOptions[0]?.dataset.college || 'No college';
  }
  function backToEdit() {
    reviewToken = null;
    editFields.hidden = false; editReview.hidden = true; editBack.hidden = true;
    document.getElementById('saveEditStudentSA').textContent = 'Review Changes';
    document.getElementById('editStudentSATitle').textContent = 'Edit Student';
  }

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
    updateCollege();
  }

  function showEditError(data) {
    const messages = [];
    Object.values(data.errors || {}).forEach((items) => items.forEach((item) => messages.push(item.message)));
    editError.textContent = messages.join(" ") || data.error || "Unable to save this student.";
    editError.hidden = false;
  }

  document.querySelectorAll(".btn-edit-student").forEach((button) => {
    button.addEventListener("click", async () => {
      if (editing) return;
      editing = true;
      editUrl = button.dataset.editUrl;
      editForm.reset();
      loadingOverlay?.classList.add('show');
      try {
        const response = await fetch(editUrl, {credentials:'same-origin', cache:'no-store', headers:{'X-Requested-With':'XMLHttpRequest'}});
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error('Unable to open this student. Reload the page and try again.');
        editSnapshot = data.snapshot;
        ['first_name', 'last_name', 'email', 'student_id'].forEach(key => { editForm.elements[key].value = data.values[key] || ''; });
        editLevel.value = data.values.educational_level || '';
        updateEditYears(data.values.year_level || '');
        updateEditDepartments(String(data.values.department || ''));
        backToEdit(); editError.hidden = true;
        editModal.classList.remove('hidden');
      } catch (error) {
        window.SchoolAdminManagement?.showToast(error.message || 'Unable to open student.', true);
      } finally { editing = false; loadingOverlay?.classList.remove('show'); }
    });
  });
  editDepartment?.addEventListener('change', updateCollege);
  editBack?.addEventListener('click', () => { if (!editing) backToEdit(); });

  editLevel?.addEventListener("change", () => {
    updateEditYears();
    updateEditDepartments();
  });
  document.getElementById("closeEditStudentSA")?.addEventListener("click", () => { if (!editing) editModal.classList.add("hidden"); });
  document.getElementById("cancelEditStudentSA")?.addEventListener("click", () => { if (!editing) editModal.classList.add("hidden"); });
  editForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (editing) return;
    editing = true;
    const saveButton = document.getElementById("saveEditStudentSA");
    const controls = ['closeEditStudentSA', 'cancelEditStudentSA', 'backEditStudentSA'].map(id => document.getElementById(id));
    controls.forEach(control => { if (control) control.disabled = true; });
    saveButton.disabled = true;
    editError.hidden = true;
    loadingOverlay?.classList.add("show");
    try {
      const body = reviewToken ? new FormData() : new FormData(editForm);
      if (reviewToken) body.set('review_token', reviewToken);
      else body.set('snapshot', editSnapshot);
      const response = await fetch(editUrl, {
        method: "POST",
        headers: {"X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value, "X-Requested-With": "XMLHttpRequest"},
        body,
      });
      const data = await response.json();
      if (!response.ok || !data.success) throw data;
      if (data.review_required) {
        reviewToken = data.review_token;
        editReview.replaceChildren();
        if (data.active_walk_ins) {
          const warning = document.createElement('p'); warning.setAttribute('role', 'status');
          warning.textContent = `This student has ${data.active_walk_ins} active walk-in ${data.active_walk_ins === 1 ? 'entry' : 'entries'}. Updating academic information preserves existing entries. The student can finish the walk-in or leave the queue.`;
          editReview.append(warning);
        }
        data.changes.forEach(([label, before, after]) => {
          const row = document.createElement('article');
          const title = document.createElement('strong'); title.textContent = label;
          const oldValue = document.createElement('p'); oldValue.textContent = `Current: ${before || 'Not provided'}`;
          const newValue = document.createElement('p'); newValue.textContent = `Updated: ${after || 'Not provided'}`;
          row.append(title, oldValue, newValue); editReview.append(row);
        });
        const note = document.createElement('p'); note.textContent = 'Existing consultations and ratings are preserved. New booking access follows the updated educational level. Notifications for faculty no longer accessible will be removed.';
        editReview.append(note);
        editFields.hidden = true; editReview.hidden = false; editBack.hidden = false;
        saveButton.textContent = 'Confirm Update';
        document.getElementById('editStudentSATitle').textContent = 'Review Student Changes';
        return;
      }
      sessionStorage.setItem("pendingToastMessage", data.message);
      window.location.reload();
    } catch (error) {
      showEditError(error);
    } finally {
      editing = false;
      loadingOverlay?.classList.remove('show');
      saveButton.disabled = false;
      controls.forEach(control => { if (control) control.disabled = false; });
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

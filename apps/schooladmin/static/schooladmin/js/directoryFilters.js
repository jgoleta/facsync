document.querySelectorAll('[data-directory-filters]').forEach(form => {
  let submitting = false;
  const levelFilter = form.querySelector('[data-student-level-filter], [data-faculty-level-filter]');
  const yearFilter = form.querySelector('[data-student-year-filter]');
  const departmentFilter = form.querySelector('[data-department-filter]');
  const collegeFilter = form.querySelector('select[name="college"]');
  const studentSearch = form.querySelector('[data-student-search]');
  const choicesElement = document.getElementById('student-filter-year-choices');
  const refreshDepartments = () => {
    if (!levelFilter || !departmentFilter) return;
    [...departmentFilter.options].forEach(option => {
      const levels = (option.dataset.studentLevels || '').split(',').filter(Boolean);
      const collegeMatches = !collegeFilter?.value || option.value === 'unassigned' || option.dataset.college === collegeFilter.value;
      const levelMatches = !levelFilter?.value || option.value === '' || option.value === 'unassigned' || levels.includes(levelFilter.value);
      option.hidden = option.value !== '' && (!collegeMatches || !levelMatches);
    });
    if (departmentFilter.selectedOptions[0]?.hidden) departmentFilter.value = '';
  };
  const refreshCollege = () => {
    if (!levelFilter || !collegeFilter) return;
    const disabled = Boolean(levelFilter.value) && levelFilter.value !== 'college';
    if (disabled) collegeFilter.value = '';
    collegeFilter.disabled = disabled;
  };
  if (levelFilter && departmentFilter) {
    levelFilter.addEventListener('change', refreshDepartments);
    collegeFilter?.addEventListener('change', refreshDepartments);
    refreshDepartments();
  }
  if (levelFilter && collegeFilter) {
    levelFilter.addEventListener('change', refreshCollege);
    refreshCollege();
  }
  if (levelFilter && yearFilter && choicesElement) {
    const yearChoices = JSON.parse(choicesElement.textContent);
    const refreshYears = () => {
      const selected = yearFilter.dataset.selected || '';
      yearFilter.replaceChildren(new Option('All grades / years', ''));
      (yearChoices[levelFilter.value] || []).forEach(([value, label]) => {
        yearFilter.appendChild(new Option(label, value));
      });
      yearFilter.value = selected;
      yearFilter.disabled = !levelFilter.value;
    };
    levelFilter.addEventListener('change', () => { yearFilter.dataset.selected = ''; refreshYears(); });
    refreshYears();
  }
  const submitFilters = () => {
    if (submitting) return;
    submitting = true;
    document.getElementById('loadingOverlay')?.classList.add('show');
    document.getElementById('managementLoading')?.classList.add('show');
    form.setAttribute('aria-busy', 'true');
    form.requestSubmit();
  };
  form.addEventListener('change', submitFilters);
  if (studentSearch) {
    let searchTimer;
    studentSearch.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(submitFilters, 300);
    });
  }
});

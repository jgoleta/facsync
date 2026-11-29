(() => {
  const level = document.querySelector('[name=educational_level]');
  const year = document.querySelector('select[name=year_level]');
  const department = document.querySelector('select[name=department]');
  if (!level || !year || !department) return;
  const years = JSON.parse(document.getElementById('student-profile-year-choices').textContent);
  const departments = JSON.parse(document.getElementById('student-profile-departments').textContent);
  const college = () => {
    document.getElementById('studentEditCollege').textContent = departments.find(unit => unit.id === department.value)?.college || 'No college';
  };
  level.addEventListener('change', () => {
    year.replaceChildren(new Option('Select grade / year', ''));
    (years[level.value] || []).forEach(([value, label]) => year.add(new Option(label, value)));
    department.replaceChildren(new Option('No department', ''));
    const matching = departments.filter(unit => unit.levels.includes(level.value));
    matching.forEach(unit => department.add(new Option(unit.name, unit.id)));
    department.required = level.value === 'college' || matching.length > 0;
    college();
  });
  department.addEventListener('change', college);
  college();
})();

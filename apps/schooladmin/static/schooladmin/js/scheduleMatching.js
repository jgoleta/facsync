(() => {
  const card = document.querySelector('.shared-window-card');
  const dialog = document.getElementById('schoolFacultySchedule');
  if (!card || !dialog) return;
  const body = dialog.querySelector('[data-school-schedule-body]');
  let controller;
  function addScheduleButtons() {
    card.querySelectorAll('input[name="faculty"]').forEach(input => {
      const label = input.closest('label');
      if (label.querySelector('[data-school-faculty]')) return;
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'school-schedule-button';
      button.dataset.schoolFaculty = input.value; button.textContent = 'View schedule';
      label.append(button);
    });
  }
  addScheduleButtons();
  card.addEventListener('plannerupdated', addScheduleButtons);
  card.addEventListener('click', async event => {
    const button = event.target.closest('[data-school-faculty]');
    if (!button) return;
    event.preventDefault();
    const date = card.querySelector('input[name="date"]');
    if (!date.checkValidity()) { date.reportValidity(); return; }
    controller?.abort(); controller = new AbortController();
    const active = controller;
    body.replaceChildren(document.getElementById('schoolScheduleSkeleton').content.cloneNode(true));
    body.setAttribute('aria-busy', 'true');
    dialog.showModal();
    try {
      const url = new URL(card.dataset.scheduleTemplate.replace('__faculty__', encodeURIComponent(button.dataset.schoolFaculty)), location.origin);
      url.searchParams.set('date', date.value);
      const response = await fetch(url, {credentials:'same-origin', cache:'no-store', signal:active.signal});
      if (response.redirected) throw new Error('Please reload and sign in again.');
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Unable to load this schedule.');
      const heading = document.createElement('p'); heading.textContent = `${data.name} · ${data.date}`;
      const list = document.createElement('ul');
      data.events.forEach(row => { const item = document.createElement('li'); item.textContent = `${row.start}${row.end ? '–' + row.end : ''}: ${row.title}`; list.append(item); });
      body.replaceChildren(heading, list);
      if (!data.events.length) { const empty = document.createElement('p'); empty.textContent = 'No schedule entries recorded for this date. Availability is unknown.'; body.append(empty); }
    } catch (error) { if (error.name !== 'AbortError' && controller === active) body.textContent = error.message; }
    finally { if (controller === active) body.removeAttribute('aria-busy'); }
  });
  dialog.querySelector('[data-close-school-schedule]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => controller?.abort());
})();

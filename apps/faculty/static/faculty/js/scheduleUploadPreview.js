// Shared, text-only rendering: CSV values must never be inserted as HTML.
window.renderScheduleUploadDetails = function (overlay, changes) {
  const details = document.createElement('div');
  details.className = 'schedule-upload-details';
  const describe = row => row ? [row.offering_id, row.title, row.subject_code, row.section,
    row.day_of_week, row.date || `${row.recurrence_start_date} to ${row.recurrence_end_date}`,
    `${row.start_time} – ${row.end_time}`, row.location].filter(Boolean).join(' · ') : '';
  for (const [key, label] of [['added', 'Add'], ['updated', 'Update'], ['unchanged', 'Unchanged'], ['removed', 'Missing from CSV — kept']]) {
    for (const item of changes[key] || []) {
      const entry = document.createElement('section');
      const heading = document.createElement('strong');
      heading.textContent = label;
      entry.appendChild(heading);
      if (item.before) {
        const before = document.createElement('p');
        before.textContent = `Current: ${describe(item.before)}`;
        entry.appendChild(before);
      }
      if (item.after) {
        const after = document.createElement('p');
        after.textContent = `CSV: ${describe(item.after)}`;
        entry.appendChild(after);
      }
      if (item.fields?.length) {
        const fields = document.createElement('p');
        fields.textContent = `Changed fields: ${item.fields.join(', ')}`;
        entry.appendChild(fields);
      }
      for (const change of item.details || []) {
        const detail = document.createElement('p');
        detail.textContent = `${change.field}: ${change.before} → ${change.after}`;
        entry.appendChild(detail);
      }
      details.appendChild(entry);
    }
  }
  overlay.querySelector('.schedule-upload-confirm-actions').before(details);
};

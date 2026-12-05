(() => {
  const form = document.getElementById('consultationForm');
  const dateInput = document.getElementById('dateSelect');
  const startInput = document.getElementById('startTimeSelect');
  const endInput = document.getElementById('endTimeSelect');
  if (!form || !dateInput || !startInput || !endInput) return;

  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  });

  function validateAppointment() {
    const parts = Object.fromEntries(formatter.formatToParts(new Date()).map(part => [part.type, part.value]));
    const today = `${parts.year}-${parts.month}-${parts.day}`;
    dateInput.min = today;
    dateInput.setCustomValidity('');
    startInput.setCustomValidity('');
    endInput.setCustomValidity('');
    if (dateInput.value && startInput.value && (dateInput.value < today || (dateInput.value === today && `${startInput.value}:00` <= `${parts.hour}:${parts.minute}:${parts.second}`))) {
      dateInput.setCustomValidity('Choose a future consultation date and time.');
    } else if (dateInput.value && new Date(`${dateInput.value}T12:00:00Z`).getUTCDay() === 0) {
      dateInput.setCustomValidity('Choose a consultation date from Monday to Saturday.');
    }
    if (startInput.value < '09:00' || startInput.value > '17:00') {
      startInput.setCustomValidity('Choose a start time between 9 AM and 5 PM (Philippine time).');
    }
    if (startInput.value && endInput.value && endInput.value <= startInput.value) {
      endInput.setCustomValidity('Choose an end time after the start time.');
    }
  }

  form.addEventListener('input', validateAppointment);
  form.addEventListener('change', validateAppointment);
  form.addEventListener('focusin', validateAppointment);
  startInput.addEventListener('input', validateAppointment);
  endInput.addEventListener('input', validateAppointment);
  document.getElementById('book-consultation-btn')?.addEventListener('click', validateAppointment);
  form.addEventListener('submit', event => {
    validateAppointment();
    if (!form.reportValidity()) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  validateAppointment();
})();

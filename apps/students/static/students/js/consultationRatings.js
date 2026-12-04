document.addEventListener('DOMContentLoaded', () => {
    const dialog = document.getElementById('consultationRatingDialog');
    const form = document.getElementById('consultationRatingForm');
    if (!dialog || !form) return;
    const error = document.getElementById('ratingError');
    const save = document.getElementById('saveRating');
    const cancel = document.getElementById('closeRatingDialog');
    const closeIcon = document.getElementById('closeRatingDialogIcon');
    const remarks = document.getElementById('ratingRemarks');
    const remarksCount = document.getElementById('ratingRemarksCount');
    const studentFeedback = window.studentFeedback;
    let trigger;
    let saving = false;
    document.addEventListener('click', event => {
        const button = event.target.closest('[data-rating-url]');
        if (!button) return;
        trigger = button;
        form.reset();
        form.action = button.dataset.ratingUrl;
        error.hidden = true;
        document.getElementById('ratingFaculty').textContent = `Consultation with ${button.dataset.faculty}`;
        const selected = [...form.elements.rating].find(input => input.value === button.dataset.rating);
        if (selected) selected.checked = true;
        remarks.value = button.dataset.remarks || '';
        remarksCount.textContent = `${remarks.value.length}/500`;
        save.textContent = button.dataset.rating ? 'Save rating' : 'Submit rating';
        dialog.showModal();
        (selected || form.elements.rating[0])?.focus();
    });
    cancel.addEventListener('click', () => dialog.close());
    closeIcon.addEventListener('click', () => dialog.close());
    remarks.addEventListener('input', () => { remarksCount.textContent = `${remarks.value.length}/500`; });
    dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
    dialog.addEventListener('close', () => trigger?.focus());
    form.addEventListener('submit', async event => {
        if (saving) return;
        event.preventDefault();
        const normalizedRemarks = remarks.value.trim().replace(/\s+/g, ' ');
        if (!form.elements.rating.value) {
            error.textContent = 'Choose a rating from 1 to 5.';
            error.hidden = false;
            return;
        }
        if (!normalizedRemarks) {
            error.textContent = 'Remarks are required.';
            error.hidden = false;
            remarks.focus();
            return;
        }
        if (normalizedRemarks.length > 500) {
            error.textContent = 'Remarks must be 500 characters or fewer.';
            error.hidden = false;
            remarks.focus();
            return;
        }
        remarks.value = normalizedRemarks;
        saving = true;
        save.disabled = cancel.disabled = true;
        save.textContent = 'Saving...';
        dialog.close();
        studentFeedback?.showLoading('Saving your rating...');
        error.hidden = true;
        try {
            const response = await fetch(form.action, {
                method: 'POST', credentials: 'same-origin',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
                body: JSON.stringify({rating: Number(new FormData(form).get('rating')), remarks: normalizedRemarks}),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Unable to save your rating. Please try again.');
            dialog.close();
            studentFeedback?.showToast('Your rating and remarks were submitted.');
            window.setTimeout(() => window.location.reload(), 700);
        } catch (failure) {
            error.textContent = failure.message;
            error.hidden = false;
            dialog.showModal();
            save.focus();
        } finally {
            saving = false;
            save.disabled = cancel.disabled = false;
            save.textContent = trigger?.dataset.rating ? 'Save rating' : 'Submit rating';
            studentFeedback?.hideLoading();
        }
    });
});

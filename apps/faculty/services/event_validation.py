"""Input limits for manually entered and uploaded schedules."""

def text_errors(title, description, room):
    errors = []
    for label, value, limit, required in (
        ('Event title', title, 40, True),
        ('Short description', description, 200, False),
        ('Room', room, 20, True),
    ):
        if not isinstance(value, str):
            errors.append(f'{label} must be text.')
        elif required and not value.strip():
            errors.append(f'{label} is required.')
        elif len(value) > limit:
            errors.append(f'{label} must be {limit} characters or fewer.')
    return errors


class ParsedRows(list):
    """Accepted rows together with errors for rejected rows."""
    def __init__(self, rows, errors):
        super().__init__(rows)
        self.errors = errors
        self.rejected_count = len({error.split(':', 1)[0] for error in errors if error.startswith('Row ')})

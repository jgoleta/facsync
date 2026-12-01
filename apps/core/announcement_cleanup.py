"""Bounded announcement retention, run by the automatic-status scheduler."""
from datetime import timedelta

from django.utils import timezone

from .models import CollegeAnnouncement


def cleanup_expired_announcements(*, limit=100):
    """Delete announcements at least 60 days past expiry in the current scope."""
    cutoff = timezone.now() - timedelta(days=60)
    eligible = CollegeAnnouncement.objects.filter(expiry__lte=cutoff)
    ids = list(eligible.order_by('expiry', 'pk').values_list('pk', flat=True)[:limit])
    # Recheck expiry so a concurrently extended notice is preserved.
    _, counts = eligible.filter(pk__in=ids).delete()
    return counts.get('core.CollegeAnnouncement', 0)

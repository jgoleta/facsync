from django.core.management.base import BaseCommand

from apps.core.announcement_cleanup import cleanup_expired_announcements


class Command(BaseCommand):
    help = 'Delete up to 100 announcements that expired at least 60 days ago.'

    def handle(self, *args, **options):
        self.stdout.write(f'Deleted {cleanup_expired_announcements()} announcements.')

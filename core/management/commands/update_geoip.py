"""Fetch the country database core/geo.py reads (DB-IP IP to Country Lite)."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.geo_fetch import fetch


class Command(BaseCommand):
    help = "Download this month's country database to GEOIP_COUNTRY_DB."

    def handle(self, *args, **options):
        path = settings.GEOIP_COUNTRY_DB
        if not fetch(path):
            raise CommandError(f'No country database fetched; {path} is unchanged.')
        self.stdout.write(self.style.SUCCESS(f'Country database saved to {path}.'))

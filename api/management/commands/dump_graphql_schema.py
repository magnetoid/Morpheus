"""Print this store's GraphQL schema (SDL), for a client's type generator.

Introspection is refused in production, so a headless build reads the schema here:
``manage.py dump_graphql_schema > schema.graphql``.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        from api.schema import get_schema

        self.stdout.write(get_schema().as_str())

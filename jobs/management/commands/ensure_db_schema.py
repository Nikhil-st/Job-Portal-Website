from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Create the Postgres schema named in DATABASE_SCHEMA if it does not exist (no-op otherwise)."

    def handle(self, *args, **opts):
        schema = getattr(settings, "DATABASE_SCHEMA", "")
        if not schema or connection.vendor != "postgresql":
            self.stdout.write("No DATABASE_SCHEMA set; nothing to do.")
            return
        with connection.cursor() as cur:
            cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')  # identifier validated in settings
        self.stdout.write(f"Schema {schema} ready.")

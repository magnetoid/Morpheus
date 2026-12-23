from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = 'api'

    def ready(self) -> None:
        # Pre-build the GraphQL schema so the first request doesn't pay the
        # plugin-discovery latency.
        import api.openapi  # noqa: F401 — the OpenAPI document's API key scheme
        from api.schema import warm_schema

        warm_schema()

"""What the OpenAPI document says about the store's own API key (`/api/schema/`)."""

from __future__ import annotations

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class APIKeyScheme(OpenApiAuthenticationExtension):
    target_class = 'core.authentication.MorpheusAPIKeyAuthentication'
    name = 'apiKey'

    def get_security_definition(self, auto_schema):
        return {'type': 'http', 'scheme': 'bearer'}

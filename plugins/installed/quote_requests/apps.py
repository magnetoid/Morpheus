from django.apps import AppConfig


class QuoteRequestsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'plugins.installed.quote_requests'
    label = 'quote_requests'
    verbose_name = 'Quote requests'

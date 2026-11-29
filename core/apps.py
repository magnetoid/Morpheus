from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        from core.utils.cache import SmartCacheInvalidator

        SmartCacheInvalidator.bind_events()

        # Transactional emails subscribe to domain events (ORDER_PLACED,
        # ORDER_PAID, etc.). Wired here so it runs once per process at
        # boot, not inside any one plugin's ready().
        from core.emails import register_handlers

        register_handlers()

        # A theme drawn for one store ships that store's logo; the store's
        # settings take it once, after the deploy's migrations (core/brand.py).
        from django.db.models.signals import post_migrate

        from core.brand import after_migrate

        post_migrate.connect(after_migrate, sender=self, dispatch_uid='core.adopt_brand')

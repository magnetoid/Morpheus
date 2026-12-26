"""Live drops + waitlist.

Scheduled release times, raffle-by-waitlist for limited stock,
push notification on the PWA, and a stock-equalising queue so
everyone gets the same chance (the Supreme / Glossier model).
Waitlists persist post-sellout ("we'll email you when it's back").

Drops are *built* from anticipation; the *waiting* is the product.
"""

from __future__ import annotations

from morpheus.app import Plugin, StorefrontBlock
from morpheus.core import events


class DropsPlugin(Plugin):
    name = 'drops'
    label = 'Drops'
    version = '1.0.0'
    description = (
        'Scheduled drops, raffle-by-waitlist for limited stock, PWA push '
        'notifications, stock-equalising queue, and post-sellout waitlists.'
    )
    has_models = True
    requires = ['catalog', 'inventory', 'pwa', 'consent']

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.drops import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

    def contribute_storefront_blocks(self) -> list:
        return [
            StorefrontBlock(
                slot='pdp_below_form',
                template='drops/blocks/drop_indicator.html',
                priority=20,
                context_keys=['product'],
            ),
        ]

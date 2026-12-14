"""Settings categories — the settings sidebar (docs/plans/dashboard-hubs-2026-10.md).

Each category is one page under ``/dashboard/settings/<slug>/``. Apps file
into one with ``SettingsPanel(category=…)`` (a form) or
``DashboardPage(nav='settings', section=…)`` (a tool card linking to the
app's own settings page); the shell adds its core forms and platform tools.
A category with nothing in it is not listed — General and Notifications
always are, they carry the store's core forms.

``apps`` ("Other apps") is the home of a panel that names no category; no
in-tree app uses it, so it is listed only when an out-of-tree app does.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SettingsCategory:
    slug: str
    label: str
    description: str
    icon: str  # any lucide icon name


# Order here is the order shown in the settings sidebar.
SETTINGS_CATEGORIES: list[SettingsCategory] = [
    SettingsCategory('general', 'General', 'Store details, markets and privacy.', 'store'),
    SettingsCategory(
        'products',
        'Products',
        'Catalogue, reviews, books, downloads and product safety.',
        'package',
    ),
    SettingsCategory(
        'payments',
        'Payments & checkout',
        'Payment methods, checkout, returns, fraud checks and subscription billing.',
        'credit-card',
    ),
    SettingsCategory(
        'shipping', 'Shipping & tax', 'Zones, rates, carriers, fulfilment and tax.', 'truck'
    ),
    SettingsCategory(
        'storefront',
        'Storefront',
        'Theme, motion and the features shoppers see.',
        'monitor-smartphone',
    ),
    SettingsCategory(
        'channels',
        'Sales channels',
        'Product feeds and ad accounts.',
        'globe',
    ),
    SettingsCategory(
        'marketing',
        'Customers & marketing',
        'CRM, loyalty, newsletter, affiliates and follow-up emails.',
        'megaphone',
    ),
    # Not 'seo': that is the app's own form, /dashboard/settings/seo/.
    SettingsCategory(
        'seo-analytics',
        'SEO & analytics',
        'Search engines, AI discovery and how visits are counted.',
        'bar-chart-3',
    ),
    SettingsCategory(
        'ai', 'AI', 'Providers, guardrails, brand voice and Linda’s engine.', 'sparkles'
    ),
    SettingsCategory(
        'notifications', 'Notifications', 'Email sender, SMTP and email templates.', 'bell'
    ),
    SettingsCategory(
        'team',
        'Team & security',
        'Roles, sign-in, bot protection and the audit log.',
        'shield-check',
    ),
    SettingsCategory(
        'developer', 'Developer', 'API tokens, webhooks, workflows and platform tools.', 'code'
    ),
    SettingsCategory('data', 'Data', 'Import, export, migration and backups.', 'database'),
    SettingsCategory(
        'apps', 'Other apps', 'Settings from apps that have not picked a category.', 'puzzle'
    ),
]

# Slugs used before v0.81.0, or by apps written against an older Morpheus.
# `/dashboard/settings/<old>/` redirects to the category it now belongs to.
CATEGORY_ALIASES = {
    'taxes': 'shipping',
    'access': 'team',
    'security': 'team',
    'settings': 'general',
    'checkout': 'payments',
    'content': 'storefront',
    'customers': 'marketing',
}


_BY_SLUG = {c.slug: c for c in SETTINGS_CATEGORIES}


def get_category(slug: str) -> SettingsCategory | None:
    return _BY_SLUG.get(slug)

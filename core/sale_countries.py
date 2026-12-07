"""Where a product may be sold, applied in one place (v0.205.0).

A book that is public domain in the US may still be protected in the EU, so the store must
not sell it there. The app that knows answers PRODUCT_SALE_COUNTRIES with a `SaleRule`; the
cart, the order, the checkout, the product page and the structured data ask this module and
never that app. No answer means sold everywhere, as before.

The buyer's countries:
- a line that ships: its shipping country;
- a download: the address country, else the country the buyer stated at checkout, AND the
  country of their connection (Cloudflare's ``CF-IPCountry``), when there is one.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

from core.hooks import MorpheusEvents, hook_registry
from core.utils.countries import country_choices, normalise_country

logger = logging.getLogger(__name__)

RULES = ('everywhere', 'only', 'except')
#: Cloudflare's codes for "no country": unknown, and the Tor network.
_NO_COUNTRY = frozenset({'XX', 'T1'})


class SaleRule(NamedTuple):
    rule: str
    countries: frozenset[str]


class NotSoldInCountry(ValueError):
    def __init__(self, product_name: str, country: str):
        self.product_name = product_name
        self.country = country
        super().__init__(f'“{product_name}” is not sold in {country_name(country)}.')


class CountryNeeded(ValueError):
    def __init__(self, product_name: str):
        self.product_name = product_name
        super().__init__(f'We need the buyer’s country to sell “{product_name}”.')


def rule_for(product_id) -> SaleRule | None:
    """The product's rule, or None (sold everywhere). Never raises."""
    try:
        answer = hook_registry.filter(
            MorpheusEvents.PRODUCT_SALE_COUNTRIES, None, product_id=str(product_id)
        )
    except Exception:  # noqa: BLE001 — an answering app's failure is no rule
        logger.exception('sale countries: could not read the rule of %s', product_id)
        return None
    if not isinstance(answer, SaleRule) or answer.rule not in RULES:
        return None
    return SaleRule(answer.rule, frozenset(answer.countries))


def sold_in(rule: SaleRule | None, country: str) -> bool:
    if rule is None or not country or rule.rule == 'everywhere':
        return True
    if rule.rule == 'only':
        return country in rule.countries
    return country not in rule.countries


def _verified_api_client(request) -> bool:
    """Set only once a token was checked: the header alone is anyone's to send, and
    would let a shopper hide the country they connect from."""
    return bool(
        getattr(request, '_morph_token_valid', False)  # agent_mcp.auth.apply_bearer_user
        or getattr(request, '_morpheus_api_key', None)  # core.authentication
        or getattr(request, 'agent_capabilities', None)  # api.permissions
    )


def connection_country(request) -> str:
    """The country Cloudflare says the visitor connects from; '' when it said none, or
    when the caller is a verified API client (its server is not the shopper)."""
    if request is None:
        return ''
    meta = getattr(request, 'META', {}) or {}
    if _verified_api_client(request):
        return ''
    code = str(meta.get('HTTP_CF_IPCOUNTRY', '') or '').strip().upper()
    if not code or code in _NO_COUNTRY:
        return ''
    return normalise_country(code)


def country_name(code: str) -> str:
    """The country's name in the active language, else the code itself."""
    return dict(country_choices()).get(code, code)


def check_line(
    *,
    product,
    ships: bool,
    address_country: str = '',
    stated_country: str = '',
    connection: str = '',
    require_country: bool = False,
) -> None:
    """Raise NotSoldInCountry or CountryNeeded when this line may not be sold."""
    rule = rule_for(product.pk)
    if rule is None or rule.rule == 'everywhere':
        return
    name = str(getattr(product, 'name', '') or product.pk)
    own = address_country if ships else (address_country or stated_country)
    if require_country and not own:
        raise CountryNeeded(name)
    countries = [own] if ships else [own, connection]
    for country in countries:
        if country and not sold_in(rule, country):
            raise NotSoldInCountry(name, country)

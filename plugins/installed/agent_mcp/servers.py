"""MCP cluster — per-audience tool whitelists.

The legacy `/mcp/v1/` endpoint stays as the "curated public reads"
alias (backward-compatible). This module adds four focused servers
that mirror Shopify's shape:

  /mcp/storefront/v1/   — catalog reads
  /mcp/cart/v1/         — same, plus cart manipulation
  /mcp/checkout/v1/     — same, plus checkout (build + quote; not the charge)
  /mcp/admin/v1/        — Linda's admin tool catalog

Auth contract: `initialize` and `tools/list` are anonymously reachable on
every cluster (so a client can discover the surface), but EXECUTING a tool
(`tools/call`) requires a valid Bearer token — except, while the store switches
on `public_storefront_mcp`, the cluster's `public` set on the storefront and
cart servers, run at a per-address or per-verified-agent rate (see
``_handle_tools_call`` in views.py). An anonymous `tools/list` then shows only
that set.

Each view sets a thread-local "active cluster" before delegating to
the existing ``rpc_endpoint`` dispatcher, then unsets it. The
dispatcher's ``_public_tools()`` honours the active cluster's
whitelist for that request.
"""

from __future__ import annotations

import threading

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

# Per-server tool whitelists. Add a tool to a server here to expose it.
STOREFRONT_TOOLS = {
    'shop.search_products',
    'shop.get_product',
    'products.search',
    'products.get',
    'cms.pages',
    'analytics.top_products',
}

# Cart / checkout add the buyer-agent build+quote tools on top of the
# storefront reads. These tool bodies live in the agentic_checkout plugin
# (which owns the cart-session model); when it is disabled they simply don't
# resolve, so the clusters fall back to storefront-only and the UCP manifest's
# cart/checkout capability reports false. COMPLETION is intentionally absent —
# the charge stays on the /acp/ REST endpoint behind payments_enabled.
#: UCP's cart capability under the spec's own tool names (R15). Their answers go
#: out as `structuredContent` too, as the UCP MCP binding asks.
UCP_CART_TOOLS = {'create_cart', 'get_cart'}
CART_TOOLS = STOREFRONT_TOOLS | {'cart.create', 'cart.add_item', 'cart.get'} | UCP_CART_TOOLS
CHECKOUT_TOOLS = CART_TOOLS | {'checkout.get_session', 'checkout.set_buyer'}

# What an anonymous caller may run, only while the store switches on
# `public_storefront_mcp` (R14): the shopper's reads, and on the cart and checkout
# servers the cart tools too. The checkout tools (a buyer's email and address)
# stay behind a token.
PUBLIC_STOREFRONT_TOOLS = {'shop.search_products', 'shop.get_product'}
PUBLIC_CART_TOOLS = (
    PUBLIC_STOREFRONT_TOOLS | {'cart.create', 'cart.add_item', 'cart.get'} | UCP_CART_TOOLS
)

# Admin: no whitelist → all tools (Linda's full catalog).
ADMIN_NAMES: set[str] | None = None

# Tools the admin server offers a token on top of Linda's catalog, resolved from the
# registry: the translation surface an outside translator works through (list what
# is missing, read an object's text, write it back). Each still needs the token's
# `i18n.*` scope, and a write its tick in the token's approvals.
ADMIN_REGISTRY_TOOLS = {
    'i18n.languages',
    'i18n.translation_status',
    'i18n.source_text',
    'i18n.get_translations',
    'i18n.set_translation',
    'i18n.set_translations',
    'i18n.approve_translation',
    # A store's pages and journal, written from outside (a content system, an agency).
    'cms.get_page',
    'cms.create_page',
    'cms.update_page',
    'cms.menus',
    'cms.save_menu',
    'cms.save_menu_item',
    'cms.remove_menu_item',
    # What a product page shows beside its text: specifications, box, needs.
    'metafields.set_product_list',
    # A product's 3D model, made in a modelling program outside the store.
    'products.3d_models',
    'products.set_3d_model',
}


_state = threading.local()


def _set_cluster(label: str, names: set[str] | None, public: set[str] | None = None) -> None:
    _state.cluster = {'label': label, 'names': names, 'public': public or set()}


def _clear_cluster() -> None:
    _state.cluster = None


def active_cluster() -> dict | None:
    """Public read accessor used by ``views._public_tools``.
    Returns the active cluster's whitelist + label, or None when the
    legacy ``/mcp/v1/`` endpoint is serving the request.
    """
    return getattr(_state, 'cluster', None)


def _make_endpoint(
    names: set[str] | None, label: str, require_auth: bool, public: set[str] | None = None
):
    """Build a Django view that runs the standard MCP dispatcher with a
    cluster-scoped tool whitelist."""
    from plugins.installed.agent_mcp import views as base_views

    @csrf_exempt
    @require_http_methods(['POST'])
    def view(request: HttpRequest) -> HttpResponse:
        _set_cluster(label, names, public)
        try:
            if require_auth and not base_views._is_authed(request):
                return JsonResponse(
                    base_views._error_envelope(
                        None,
                        base_views._E_AUTH,
                        f'authentication required for {label} server',
                    ),
                    status=401,
                )
            return base_views.rpc_endpoint(request)
        finally:
            _clear_cluster()

    view.__name__ = f'mcp_{label}_endpoint'
    view.__qualname__ = view.__name__
    return view


storefront_endpoint = _make_endpoint(STOREFRONT_TOOLS, 'storefront', False, PUBLIC_STOREFRONT_TOOLS)
cart_endpoint = _make_endpoint(CART_TOOLS, 'cart', False, PUBLIC_CART_TOOLS)
# The UCP profile names this server when checkout is on, so it opens the same
# cart tools to anonymous callers; the checkout tools keep their token.
checkout_endpoint = _make_endpoint(CHECKOUT_TOOLS, 'checkout', False, PUBLIC_CART_TOOLS)
admin_endpoint = _make_endpoint(ADMIN_NAMES, 'admin', True)

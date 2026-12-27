"""
Hardened GraphQL view.

- Pre-validates queries for depth/alias limits to mitigate DoS-style nested queries.
- Maps PermissionDenied raised from resolvers to a clean GraphQL error code.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from graphql import GraphQLError
from graphql.language.ast import FieldNode, FragmentDefinitionNode, FragmentSpreadNode
from strawberry.django.views import GraphQLView

logger = logging.getLogger('morpheus.api.graphql')


def attach_api_key(request: HttpRequest) -> None:
    """Put the active `core.APIKey` a Bearer header names on the request.

    `has_scope` judges such a caller by the key's own scopes; /v1/ does the same
    through `core.authentication`. Until v0.219.0 only /graphql/agent/ read them.
    """
    scheme, _, token = (request.headers.get('Authorization') or '').partition(' ')
    if scheme.lower() != 'bearer' or not token.strip():
        return
    from core.models import APIKey, hash_api_key

    key = (
        APIKey.objects.select_related('channel')
        .filter(key_hash=hash_api_key(token.strip()), is_active=True)
        .first()
    )
    if key is not None:
        request._morpheus_api_key = key


def _apply_customer_token(request: HttpRequest) -> None:
    """A headless shop's shopper: ``X-Customer-Token`` names who the request is for.

    Read only when no Bearer token is sent (that is an agent or an integration). A header
    that names nobody leaves the request anonymous, whatever its cookie says.
    """
    from core.auth import customer_tokens

    token = request.META.get(customer_tokens.HEADER)
    if not token or request.META.get('HTTP_AUTHORIZATION', '').startswith('Bearer '):
        return
    from django.contrib.auth.models import AnonymousUser

    user = customer_tokens.user_for(token)
    request.user = user if user is not None else AnonymousUser()
    request._morpheus_customer_token = user is not None


class MorpheusGraphQLView(GraphQLView):
    """GraphQL view with extra hardening."""

    agent_only = False

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        # Bearer-token auth: external agents present an MCP token from
        # /dashboard/apps/agent_mcp/tokens/ in the Authorization header
        # so they don't have to juggle Django session cookies. When a
        # valid token is presented, `request.user` is replaced with a
        # synthetic staff service user so resolvers that check
        # `is_staff` (the catalog mutations) accept the call. No-op
        # otherwise; session cookies still work.
        try:
            from plugins.installed.agent_mcp.auth import apply_bearer_user

            if not apply_bearer_user(request):
                attach_api_key(request)
        except Exception as e:  # noqa: BLE001 — never block the request on auth resolver
            logger.warning('agent_mcp: bearer auth resolver failed: %s', e, exc_info=True)
        _apply_customer_token(request)

        if self.agent_only and not getattr(request, 'agent_capabilities', None):
            return JsonResponse(
                {'error': 'Unauthorized: missing or invalid Agent Token'},
                status=401,
            )

        # Pre-validate before strawberry parses/executes the query, whichever way
        # it arrived. Also pull the operation type so we can set cache headers below.
        body_dict: dict[str, Any] | None = None
        for candidate in self._operations(request):
            if request.method == 'POST' and body_dict is None:
                body_dict = candidate
            try:
                self._validate_complexity(candidate, allow_introspection=self.agent_only)
            except GraphQLError as e:
                return JsonResponse({'errors': [{'message': str(e)}]}, status=400)

        response = super().dispatch(request, *args, **kwargs)
        self._attach_cache_headers(request, response, body_dict)
        return response

    @staticmethod
    def _operations(request: HttpRequest) -> list[dict[str, Any]]:
        """Every operation the request carries: a JSON body (one or a list), a
        multipart form's ``operations`` field, or a GET's ``query``."""
        raw: Any = None
        if request.method == 'GET':
            query = request.GET.get('query')
            raw = {'query': query} if query else None
        elif request.method == 'POST':
            content_type = request.content_type or ''
            try:
                if content_type == 'application/json':
                    raw = json.loads(request.body or b'{}')
                elif content_type.startswith('multipart/form-data'):
                    raw = json.loads(request.POST.get('operations') or '{}')
            except (json.JSONDecodeError, UnicodeDecodeError):
                raw = None
        found = raw if isinstance(raw, list) else [raw]
        return [one for one in found if isinstance(one, dict)]

    def _attach_cache_headers(
        self,
        request: HttpRequest,
        response: HttpResponse,
        body: dict[str, Any] | None,
    ) -> None:
        """Emit Cache-Control + Vary on the GraphQL response so a CDN
        in front of the origin (Cloudflare) can cache identical read
        queries at the edge.

        Cacheable only when:
          - response status is 2xx
          - operation is a `query` (not mutation/subscription)
          - request carries no Authorization header and no agent token
          - storefront plugin config `graphql_edge_cache_ttl` > 0

        Otherwise: `Cache-Control: no-store, private` so neither the
        browser nor any intermediary stashes a session-coloured payload.

        IMPORTANT: Cloudflare does not cache POST responses out of the
        box. To actually benefit from this header for POST /graphql/,
        the merchant needs a Cloudflare Cache Rule that opts POST in.
        See docs/UI_STYLE_GUIDE.md §11 (or the Caching settings page).
        """
        try:
            if response.status_code >= 300:
                response['Cache-Control'] = 'no-store, private'
                return

            is_authenticated = bool(
                request.META.get('HTTP_AUTHORIZATION')
                or request.META.get('HTTP_X_CUSTOMER_TOKEN')
                or request.META.get('HTTP_X_CART_TOKEN')
                or getattr(request, 'user', None)
                and request.user.is_authenticated
                or getattr(request, 'agent_capabilities', None)
            )

            op_type = self._operation_type(body)
            ttl = self._graphql_edge_ttl()

            if op_type == 'query' and not is_authenticated and ttl > 0:
                response['Cache-Control'] = f'public, s-maxage={ttl}, max-age=0, must-revalidate'
                # Vary on Authorization so CF correctly separates
                # anonymous from authenticated cached entries even if
                # the CF rule keys on full URL only.
                response['Vary'] = 'Authorization, Cookie, Accept-Encoding'
                # Cache-Tag = comma-list of tags CF can purge by. We
                # always emit the generic `graphql:query` tag for
                # nuclear "purge all queries" + per-entity tags derived
                # from the query so a single product change can
                # invalidate only the entries that reference it.
                tags = ['graphql', 'graphql:query']
                tags.extend(self._extract_entity_tags(body))
                # CF caps Cache-Tag headers at 16 KB and 1000 tags.
                # In practice a single query touches a handful of
                # entities — slice defensively anyway.
                response['Cache-Tag'] = ','.join(tags[:200])
            else:
                response['Cache-Control'] = 'no-store, private'
        except Exception as e:  # noqa: BLE001 — never block the response over a header bug
            logger.debug('graphql cache-header attach failed: %s', e)

    @staticmethod
    def _operation_type(body: dict[str, Any] | None) -> str:
        """Return 'query' / 'mutation' / 'subscription' or '' if unknown.

        Cheap parse — looks at the first non-whitespace keyword in the
        query string. A full graphql.parse() would be exact but the
        keyword sniff is fine for the cache decision and 50× faster.
        """
        if not isinstance(body, dict):
            return ''
        q = (body.get('query') or '').lstrip()
        if not q:
            return ''
        # Anonymous query shorthand starts with `{` → it's a query.
        if q.startswith('{'):
            return 'query'
        first_word = q.split(None, 1)[0].lower()
        return first_word if first_word in ('query', 'mutation', 'subscription') else ''

    @staticmethod
    def _extract_entity_tags(body: dict[str, Any] | None) -> list[str]:
        """Derive per-entity Cache-Tags from the GraphQL query.

        Scans the parsed query AST for fields whose names match a
        known entity-resolver (productBySlug, productById, category,
        categoryBySlug, page, collection…) and extracts the entity
        identifier from the field's arguments. Returns tags like:

            product:hamlet, product:macbeth, category:fiction, page:about

        That lets the cloudflare-purge hooks fire surgical purges:

            on product update for slug=hamlet
              → purge_tags(['product:hamlet'])
              → CF drops only the cached responses that reference Hamlet

        Best-effort: any parse failure / unknown shape returns []
        rather than blocking the response.
        """
        if not isinstance(body, dict):
            return []
        query_str = body.get('query') or ''
        if not query_str:
            return []
        variables = body.get('variables') if isinstance(body.get('variables'), dict) else {}

        # Field-name → tag-prefix + argument-name mapping. Only fields
        # the storefront actually queries are listed here; adding a new
        # entity = one row.
        TAG_MAP = {
            # field name              tag prefix       id-arg names (try in order)
            'product': ('product', ('slug', 'id')),
            'productBySlug': ('product', ('slug',)),
            'productById': ('product', ('id',)),
            'category': ('category', ('slug', 'id')),
            'categoryBySlug': ('category', ('slug',)),
            'collection': ('collection', ('slug', 'id')),
            'collectionBySlug': ('collection', ('slug',)),
            'page': ('page', ('slug', 'id')),
            'pageBySlug': ('page', ('slug',)),
            'author': ('author', ('slug', 'id')),
            'authorBySlug': ('author', ('slug',)),
            'vendor': ('vendor', ('slug', 'id')),
        }

        try:
            from graphql.language.ast import (
                FieldNode,
                IntValueNode,
                StringValueNode,
                VariableNode,
            )

            from api.parsing import parsed_document

            document = parsed_document(query_str) if isinstance(query_str, str) else None
            if document is None:
                return []
        except Exception:  # noqa: BLE001 — strawberry will surface the canonical error
            return []

        tags: set[str] = set()

        def _arg_value(arg_value_node, variables):
            if isinstance(arg_value_node, (StringValueNode, IntValueNode)):
                return str(arg_value_node.value)
            if isinstance(arg_value_node, VariableNode):
                return variables.get(arg_value_node.name.value)
            return None

        def visit(node):
            for selection in (
                getattr(node.selection_set, 'selections', [])
                if getattr(node, 'selection_set', None)
                else []
            ):
                if isinstance(selection, FieldNode):
                    fname = selection.name.value
                    mapping = TAG_MAP.get(fname)
                    if mapping is not None:
                        prefix, id_args = mapping
                        args = {a.name.value: a.value for a in (selection.arguments or [])}
                        for id_arg in id_args:
                            if id_arg in args:
                                val = _arg_value(args[id_arg], variables or {})
                                if val:
                                    tags.add(f'{prefix}:{val}')
                                    break
                    visit(selection)

        for definition in document.definitions:
            visit(definition)

        return sorted(tags)

    @staticmethod
    def _graphql_edge_ttl() -> int:
        """Read the merchant-configured edge TTL for GraphQL queries.

        Stored on storefront PluginConfig — falls back to 0 (no edge
        caching) when unconfigured so the default behaviour is safe.
        """
        try:
            from plugins.registry import app_registry

            p = app_registry.get('storefront')
            if p is None:
                return 0
            return max(0, int(p.get_config().get('graphql_edge_cache_ttl') or 0))
        except Exception:  # noqa: BLE001
            return 0

    @staticmethod
    def _validate_complexity(data: dict[str, Any], *, allow_introspection: bool = False) -> None:
        """Reject queries that exceed depth/alias limits, or — in production —
        attempt schema introspection. Runs before strawberry parses/executes.

        ``allow_introspection=True`` (set by the agent-auth route) lets
        Bearer-authenticated clients hit ``__schema`` / ``__type`` — they
        need it to generate typed clients from the live schema.
        """
        query = data.get('query')
        if not query:
            return

        max_depth = getattr(settings, 'GRAPHQL_MAX_QUERY_DEPTH', 10)
        max_aliases = getattr(settings, 'GRAPHQL_MAX_ALIASES', 15)
        block_introspection = (
            not allow_introspection
            and not settings.DEBUG
            and getattr(settings, 'GRAPHQL_DISABLE_INTROSPECTION_IN_PROD', True)
        )

        from api.parsing import parsed_document

        document = parsed_document(query) if isinstance(query, str) else None
        if document is None:  # let strawberry produce the canonical error
            logger.debug('Query parse failed in pre-validation')
            return

        max_fields = getattr(settings, 'GRAPHQL_MAX_FIELDS', 2500)
        fragments = {
            d.name.value: d for d in document.definitions if isinstance(d, FragmentDefinitionNode)
        }
        alias_count = 0
        field_count = 0

        def count() -> None:
            nonlocal field_count
            field_count += 1
            if field_count > max_fields:
                raise GraphQLError(f'Query exceeds maximum fields of {max_fields}')

        def visit(node: Any, depth: int, inside: tuple[str, ...]) -> None:
            nonlocal alias_count
            if depth > max_depth:
                raise GraphQLError(f'Query exceeds maximum depth of {max_depth}')
            selection_set = getattr(node, 'selection_set', None)
            if not selection_set:
                return
            for selection in selection_set.selections:
                if isinstance(selection, FragmentSpreadNode):
                    # A fragment is counted where it is used, as if written there.
                    # The spread counts too: fragments that only spread other
                    # fragments would otherwise fan out without ever adding a field.
                    count()
                    name = selection.name.value
                    if name in inside:
                        raise GraphQLError(f'Fragment {name} uses itself')
                    fragment = fragments.get(name)
                    if fragment is not None:
                        visit(fragment, depth, (*inside, name))
                    continue
                if isinstance(selection, FieldNode):
                    name = selection.name.value
                    if block_introspection and name in ('__schema', '__type'):
                        raise GraphQLError(
                            'GraphQL introspection is disabled in production.',
                        )
                    count()
                    if selection.alias is not None:
                        alias_count += 1
                        if alias_count > max_aliases:
                            raise GraphQLError(
                                f'Query exceeds maximum aliases of {max_aliases}',
                            )
                    visit(selection, depth + 1, inside)
                else:  # an inline fragment adds no level of its own
                    visit(selection, depth, inside)

        for definition in document.definitions:
            if not isinstance(definition, FragmentDefinitionNode):
                visit(definition, 0, ())


def morpheus_graphql_view(agent_only: bool = False):
    """Factory used from urls.py to wire the singleton schema into a view.

    The agent-auth route is wrapped in ``csrf_exempt`` — it uses Bearer
    tokens, never session cookies, so the CSRF middleware would just
    block legitimate external clients (Lumina, Claude Desktop, etc.).
    The main route skips CSRF only for a request that carries
    ``Authorization: Bearer`` (the token is the proof; CORS keeps the header
    to the store's own origins), so an external agent's cookie-less POST
    reaches the token check while a session request is still CSRF-checked.
    Until v0.94.0 it had no exemption and every external POST got a 403.
    """
    from api.schema import get_schema
    from core.auth.csrf import csrf_exempt_for_bearer

    view = MorpheusGraphQLView.as_view(schema=get_schema(), agent_only=agent_only)
    if agent_only:
        return csrf_exempt(view)
    return csrf_exempt_for_bearer(view)

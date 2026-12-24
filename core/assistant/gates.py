"""Linda's per-tool-call enforcement chain, callable from any dispatcher.

This is the chain the in-process loop has always run before dispatching a tool
(scope → budget → deadline → approval), lifted out of ``Assistant._gate_reason`` so the MCP
edge can run the SAME code for a Janus turn. Two copies of a safety check drift,
and the looser copy wins where it is read (see CLAUDE.md, ``PROTECTED_PLUGINS``);
one function cannot.

The cooperative deadline (``context['deadline']``, a ``time.monotonic()`` stamp)
only means something inside the process that set it, so the MCP edge passes no
such key and that check is a no-op there. A Janus turn's deadline is its turn
token's expiry, enforced when the token is verified.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger('morpheus.assistant.gates')

#: Linda's scope profile — the store domains a merchant's assistant works in.
#: A contributed tool wanting a scope outside it (a shopper's cart, a new domain)
#: is denied until it is deliberately added here. Every write inside it still
#: needs the merchant's own yes at the MCP edge (``linda_turn.needs_consent``).
LINDA_SCOPES: tuple[str, ...] = (
    'system.read',
    'system.write',
    'diagnostics.read',
    'catalog.read',
    'catalog.write',
    'inventory.read',
    'inventory.write',
    'orders.read',
    'orders.write',
    'orders.cancel',
    'customers.read',
    'customers.write',
    'crm.read',
    'crm.write',
    'analytics.read',
    'seo.read',
    'seo.write',
    'content.write',
    'cms.read',
    'cms.write',
    'promotions.read',
    'promotions.write',
    'gift_cards.read',
    'gift_cards.write',
    'shipping.read',
    'shipping.write',
    'tax.read',
    'tax.write',
    'markets.read',
    'markets.write',
    'affiliates.read',
    'affiliates.write',
    'b2b.read',
    'b2b.write',
    'i18n.read',
    'i18n.write',
)

#: The dashboard capability (core/authz.py, rbac's roles) each scope of Linda's
#: profile stands for. A staff member's Janus may do what their role lets them do on
#: the dashboard, no more: an inventory manager's Janus cannot switch apps off. The
#: tier is the person's, never a token's (docs/plans/janus-core-brain-2026-10.md, B).
CAPABILITY_FOR_SCOPE: dict[str, str] = {
    'diagnostics.read': 'system.read',
    'orders.cancel': 'orders.refund',
    'customers.read': 'crm.read',
    'customers.write': 'crm.write',
    'content.write': 'cms.write',
    'promotions.read': 'marketing.read',
    'promotions.write': 'marketing.write',
    'i18n.read': 'system.read',
    'i18n.write': 'system.write',
    'markets.read': 'catalog.read',
    'markets.write': 'catalog.write',
}


def person_scopes(user) -> tuple[str, ...]:
    """Linda's profile, narrowed to what this person's role grants.

    Only while the store enforces roles. Under the default "log only" the dashboard
    denies nothing, so neither does Janus; superusers always hold everything.
    """
    from core import authz

    if getattr(user, 'is_superuser', False) or authz.enforcement_mode() != authz.MODE_ENFORCE:
        return LINDA_SCOPES
    held: dict[str, bool] = {}
    allowed = []
    for scope in LINDA_SCOPES:
        capability = CAPABILITY_FOR_SCOPE.get(scope, scope)
        if capability not in held:
            held[capability] = authz.has_capability(user, capability)
        if held[capability]:
            allowed.append(scope)
    return tuple(allowed)


# An automation's conversation: `user:<owner pk>:auto:<automation id>`.
_AUTOMATION_MARK = ':auto:'


def automation_key(user_pk, automation_id) -> str:
    """The conversation a scheduled automation runs in, owned by its owner."""
    return f'user:{user_pk}{_AUTOMATION_MARK}{automation_id}'


def is_automation_key(conversation_key: str) -> bool:
    return _AUTOMATION_MARK in (conversation_key or '')


# An external agent's conversation: `ext:<API token id>:chat:<hex>` (ADR 0039).
# The token is the conversation's principal; only that token continues it.
_EXTERNAL_PREFIX = 'ext:'
_EXTERNAL_CHAT = ':chat:'


def external_key(principal: str, chat: str) -> str:
    """The conversation an external agent's token holds with Janus."""
    return f'{_EXTERNAL_PREFIX}{principal}{_EXTERNAL_CHAT}{chat}'


def is_external_key(conversation_key: str) -> bool:
    return (conversation_key or '').startswith(_EXTERNAL_PREFIX)


def principal_of(conversation_key: str) -> str:
    """The token id an external conversation belongs to, or ''."""
    if not is_external_key(conversation_key):
        return ''
    rest = conversation_key[len(_EXTERNAL_PREFIX) :]
    principal, sep, _chat = rest.partition(_EXTERNAL_CHAT)
    return principal if sep else ''


def gate_reason(  # noqa: PLR0911 — flat guard chain, mirrors AgentRuntime
    *,
    tool,
    tool_name: str,
    args: dict,
    scopes,
    context: dict | None,
    conversation_key: str,
    human_message: str,
    spent_tokens: int = 0,
    token_budget: int = 0,
    human_message_at: float | None = None,
    needs_consent: bool | None = None,
    external_approved: frozenset[str] | None = None,
) -> str | None:
    """Return a refusal reason, or ``None`` to let the call through.

    ``needs_consent`` overrides the tool's own ``requires_approval`` flag. The MCP
    edge sets it for Linda, who needs the merchant's yes for every write.

    ``external_approved`` is the set of protected tools the merchant approved for
    the API token an external conversation belongs to. On an external key it
    replaces consent: nothing said in that conversation approves anything, so a
    call is allowed only when the token could make it itself (ADR 0039).
    """
    # Scope: an under-scoped caller never reaches an over-scoped tool.
    try:
        from core.agents.policies import ScopeDenied, enforce_policy

        enforce_policy(scopes=list(scopes), required=list(getattr(tool, 'scopes', None) or []))
    except ScopeDenied as e:
        return str(e)
    except Exception:  # noqa: BLE001 — a broken policy import must not open the gate
        logger.warning('assistant: scope check unavailable', exc_info=True)
        return 'scope_check_unavailable'

    # Token budget (0 = unlimited) and the cooperative wall-clock deadline — a
    # timed-out turn stops issuing NEW tool calls instead of running on as a
    # zombie (the reason AgentRuntime polls `context['deadline']`).
    try:
        from core.agents.policies import BudgetExceeded, enforce_budget
        from core.agents.runtime import _deadline_exceeded

        enforce_budget(spent=spent_tokens, cap=token_budget or None)
        if _deadline_exceeded(context or {}):
            return 'deadline_exceeded'
    except BudgetExceeded:
        return 'budget_exceeded'
    except Exception:  # noqa: BLE001 — budget/deadline are advisory, not a gate
        logger.debug('assistant: budget/deadline check skipped', exc_info=True)

    # Approval — kernel-verified HUMAN consent. Staged mode is exempt only for
    # tools that actually stage (`supports_staging`): such a tool records an
    # OpsProposal for review instead of executing, and that proposal IS the
    # sign-off. A tool with no staging path must still pass the gate, or the
    # exemption reopens the S1 hole for the staged path.
    staged = isinstance(context, dict) and context.get('staged')
    staged_exempt = staged and getattr(tool, 'supports_staging', False)
    if needs_consent is None:
        needs_consent = bool(getattr(tool, 'requires_approval', False))
    if needs_consent and not staged_exempt and is_external_key(conversation_key):
        # An external agent's own words are stored like a merchant's message, so the
        # consent kernel would read its "yes" as the merchant's. It is never asked.
        # The token's grant is the merchant's prior, explicit consent: its scopes
        # (checked above, the edge passes Linda's profile narrowed to them) and,
        # for a protected tool, the merchant's tick for this token.
        if external_approved is None:
            return 'external_cannot_approve: this conversation belongs to an API token.'
        if getattr(tool, 'requires_approval', False) and tool_name not in external_approved:
            return (
                'external_needs_grant: this is a protected change. The merchant has not '
                'approved it for the API token this conversation belongs to. Do not make '
                'it; say what you would change, so the agent can ask the merchant to '
                'approve the tool for its token.'
            )
        return None
    if needs_consent and not staged_exempt:
        # Nobody is watching a scheduled automation, and its prompt is stored like
        # a message: a prompt saying "…ok" on a short schedule would land after the
        # previous run's proposal and approve it. An automation never approves.
        if is_automation_key(conversation_key):
            return (
                'automation_cannot_approve: this is a scheduled automation and nobody is '
                'here to approve a change. Do not make it — say what you would change and '
                'why, so the merchant can ask for it in a chat.'
            )
        from core.assistant import consent

        if not consent.consume(
            conversation_key=conversation_key,
            tool_name=tool_name,
            args=args,
            human_message=human_message,
            human_message_at=human_message_at,
        ):
            consent.request(conversation_key=conversation_key, tool_name=tool_name, args=args)
            return (
                'approval_required: tell the user exactly what this will do and ask them '
                'to confirm. Do NOT re-call until they have answered — their own reply is '
                'what authorises it, not a `confirmed` argument.'
            )
    return None


def is_write_tool(tool) -> bool:
    return bool(getattr(tool, 'requires_approval', False)) or any(
        'write' in s or s in ('orders.cancel', 'selfdev')
        for s in (getattr(tool, 'scopes', None) or [])
    )


# ── Linda's tool rules ──────────────────────────────────────────────────────
# One copy, read by the MCP edge's catalogue (agent_mcp/linda_turn.py) and by the
# Help page's "What Linda can do here" (release_notes/help_facts.py); two copies
# of a rule drift, and the page would promise tools she is never offered.

#: A shopper's own cart, checkout and wishlist, and the shop as a shopper reads it
#: (`shop.*`, catalog/shopper_tools.py) — not the merchant's.
SHOPPER_PREFIXES: tuple[str, ...] = ('cart.', 'checkout.', 'wishlist.', 'shop.')

#: Platform internals: only in Developer mode (superusers).
DEVELOPER_TOOLS: frozenset[str] = frozenset(
    {
        'db.list_models',
        'db.count_rows',
        'db.describe_model',
        'run_python',
        'fs.list_dir',
        'fs.read_file',
        'fs.search_files',
        'system.disk_usage',
        'system.git_log',
        'system.server_info',
        'logs.search',
        'platform.capabilities',
        'plugins.describe',
        'delegate.list_agents',
        'delegate.invoke_agent',
        # Blocks for up to 300s inside a turn that has far less.
        'delegate.wait_for_workers',
    }
)

#: Tools Linda never gets.
NOT_LINDAS: frozenset[str] = frozenset(
    {
        # Duplicates of the tool Linda uses for the same job; two names for one job
        # cost her a step deciding.
        'catalog.find_products',  # products.search
        'catalog.get_product',  # products.get
        'analytics.revenue_summary',  # analytics.summary
        'cms.list_pages',  # cms.pages
        'orders.list_recent',  # orders.search
        'plugins.enable',  # plugins.toggle
        'plugins.disable',  # plugins.toggle
        # Staff roles are account administration, not store work.
        'rbac.grant_role',
        'rbac.revoke_role',
        # UCP's cart tools (R15) carry the spec's names, with no shopper prefix.
        'create_cart',
        'get_cart',
    }
)

#: Never an API token's, nor Janus's when it works for one:
#: - the shop memory: every Linda turn reads it as "what you know about this store", so
#:   a token that could write it would speak in every merchant's chat. Linda saves a
#:   fact only on the merchant's own yes.
#: - the Worker: it holds every merchant scope and runs the job it is handed, so a
#:   token with `system.write` could make changes its own scopes forbid.
#: - `run_python`: its script calls any read tool in the catalogue, and the bridge
#:   checks no scope for a caller that is not an agent run, so a token holding only
#:   `system.read` read orders, customers and the shop memory through it.
NOT_FOR_TOKENS: frozenset[str] = frozenset(
    {
        'memory.recall',
        'memory.remember',
        'memory.forget',
        'run_python',
        'delegate.spawn_workers',
        'delegate.invoke_agent',
        'delegate.poll_workers',
        'delegate.wait_for_workers',
    }
)

#: Tools that act on the world without declaring a write scope.
CONSENT_ALSO: frozenset[str] = frozenset(
    {
        'delegate.spawn_workers',  # background runs that spend AI credits
        'meta.sync_audience',  # uploads customer emails to Meta
    }
)
#: Write-scoped tools that only compute and store their own report.
NO_CONSENT: frozenset[str] = frozenset({'seo.audit_product', 'reports.file'})


def linda_tool(tool, *, developer: bool = False) -> bool:
    """Whether Linda is ever offered this tool, before her scope profile and mode:
    never a shopper's tool or one in NOT_LINDAS, and a platform internal only in
    Developer mode."""
    name = getattr(tool, 'name', '') or ''
    if name in NOT_LINDAS or name.startswith(SHOPPER_PREFIXES):
        return False
    return developer or name not in DEVELOPER_TOOLS


def needs_consent(tool) -> bool:
    """Whether a Linda call needs the merchant's own yes first.

    Every write does. The Worker's per-tool ``requires_approval`` flags were set
    for a background agent with its own approval queue, and many writes carry
    none (catalog.update_product, orders.mark_shipped, crm.reply_support); in a
    chat, whatever Linda read could otherwise steer her into making one.
    """
    if getattr(tool, 'requires_approval', False):
        return True
    if getattr(tool, 'name', '') in NO_CONSENT:
        return False
    return getattr(tool, 'name', '') in CONSENT_ALSO or is_write_tool(tool)


def audit_write_tool(
    *,
    tool,
    args,
    payload,
    error_msg: str,
    conversation_key: str,
    user,
    is_write: bool | None = None,
) -> None:
    """Record a write-tool attempt to core.audit (fail-soft). Reads are skipped.

    A merchant auditing "what did the AI change?" must be able to answer from the
    audit log, not by re-reading conversations — and a REFUSED write is more
    interesting than a successful one, so callers audit refusals too.
    """
    try:
        if not (is_write_tool(tool) if is_write is None else is_write):
            return
        from core.audit.services import record

        record(
            event_type='assistant.tool_write',
            actor=user if getattr(user, 'pk', None) else None,
            target=getattr(tool, 'name', ''),
            severity='warning' if error_msg else 'info',
            metadata={
                'args': json.dumps(args, default=str)[:2000],
                'output_head': json.dumps(payload, default=str)[:500],
                'error': (error_msg or '')[:300],
                'conversation': conversation_key,
            },
        )
    except Exception:  # noqa: BLE001 — auditing must never break the turn
        logger.debug('assistant: write-tool audit skipped', exc_info=True)


def latest_human_turn(conversation_key: str) -> tuple[str, float]:
    """The newest ``role='user'`` message stored for a conversation, and when it was sent.

    Consent is spent only by the human's own words, and this is the one input a
    tool result, product description or fetched page can never write — the chat
    view stores it before the engine starts. The timestamp lets consent refuse a
    message that predates the proposal. An unreadable timestamp is ``0.0``, which
    predates everything, so it fails closed.
    """
    from datetime import datetime

    try:
        from core.assistant.persistence import get_default_store

        for msg in reversed(
            get_default_store().history(conversation_key=conversation_key, limit=30)
        ):
            if msg.role != 'user':
                continue
            try:
                sent_at = datetime.fromisoformat(msg.at).timestamp() if msg.at else 0.0
            except (TypeError, ValueError):
                sent_at = 0.0
            if msg.tool_name == 'answer':
                # A click on one of assistant.ask's buttons: the words are Linda's
                # own choices, so it is the latest message but approves nothing.
                return '', sent_at
            return msg.content or '', sent_at
    except Exception:  # noqa: BLE001 — no message means no consent, never an error
        logger.debug('assistant: latest human message unavailable', exc_info=True)
    return '', 0.0


def awaiting_answer(conversation_key: str) -> bool:
    """Whether the newest message answers something Linda left open: a change held
    for approval, or a question she asked. An unreadable conversation counts as one,
    so a doubt keeps the chat as it is. An automation's and an external agent's
    chats never wait: nobody in them can approve.
    """
    if is_automation_key(conversation_key) or is_external_key(conversation_key):
        return False
    try:
        from core.assistant.models import AssistantMessage

        rows = AssistantMessage.objects.filter(conversation__key=conversation_key).order_by(
            '-created_at'
        )
        seen_newest = False
        for role, name, output in rows.values_list('role', 'tool_name', 'tool_output')[:80]:
            if role == 'user':
                if seen_newest:
                    return False
                seen_newest = True
            elif role == 'tool' and seen_newest:
                error = output.get('error') if isinstance(output, dict) else ''
                if name == 'assistant.ask' or str(error or '').startswith('approval_required'):
                    return True
    except Exception:  # noqa: BLE001 — see the docstring
        logger.debug('assistant: conversation unreadable', exc_info=True)
        return True
    return False


def first_human_turn_after(conversation_key: str, after: float) -> float | None:
    """When the first ``role='user'`` message sent after ``after`` was stored, or None.

    Consent is spent only by the message that answered a proposal
    (``consent.consume``). This reads every stored message, not the last 30 a turn
    replays, which a long turn's tool rows push the answer out of. An unreadable
    conversation gives None, which approves nothing.
    """
    from datetime import UTC, datetime

    try:
        from core.assistant.models import AssistantMessage

        sent = (
            AssistantMessage.objects.filter(
                conversation__key=conversation_key,
                role='user',
                created_at__gt=datetime.fromtimestamp(after, UTC),
            )
            .order_by('created_at')
            .values_list('created_at', flat=True)
            .first()
        )
    except Exception:  # noqa: BLE001 — no message means no consent, never an error
        logger.debug('assistant: human messages unavailable', exc_info=True)
        return None
    return sent.timestamp() if sent else None

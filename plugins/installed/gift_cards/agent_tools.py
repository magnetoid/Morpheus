"""Gift card agent tools."""

from __future__ import annotations

from decimal import Decimal

from djmoney.money import Money

from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='gift_cards.issue',
    description='Issue a new gift card for a specified amount.',
    scopes=['gift_cards.write'],
    schema={
        'type': 'object',
        'properties': {
            'amount': {'type': 'number', 'exclusiveMinimum': 0},
            'currency': {'type': 'string', 'description': "Left out, the store's own."},
            'email': {'type': 'string', 'description': 'Recipient email (optional)'},
            'note': {'type': 'string'},
            'expires_on': {'type': 'string', 'description': 'YYYY-MM-DD; left out, never.'},
        },
        'required': ['amount'],
    },
    requires_approval=True,
)
def issue_gift_card_tool(
    *,
    amount: float,
    currency: str = '',
    email: str = '',
    note: str = '',
    expires_on: str = '',
    context=None,
) -> ToolResult:
    from core.pricing import store_currency
    from plugins.installed.gift_cards.forms import IssueGiftCardForm
    from plugins.installed.gift_cards.services import issue

    form = IssueGiftCardForm(
        {
            'amount': Decimal(str(amount)),
            'currency': currency or store_currency(),
            'issued_to_email': email,
            'note': note,
            'expires_at': expires_on,
        }
    )
    if not form.is_valid():
        raise ToolError(' '.join(f'{k}: {e}' for k, v in form.errors.items() for e in v))
    cd = form.cleaned_data
    card = issue(
        amount=Money(cd['amount'], cd['currency']),
        email=cd['issued_to_email'],
        issued_by=(context or {}).get('user'),
        note=cd['note'],
        expires_at=cd['expires_at'],
    )
    return ToolResult(
        output={
            'code': card.code,
            'balance': str(card.balance.amount),
            'currency': str(card.balance.currency),
        },
        display=f'Issued {card.balance} → code {card.code}',
    )


@tool(
    name='gift_cards.lookup',
    description='Look up a gift card by code.',
    scopes=['gift_cards.read'],
    schema={
        'type': 'object',
        'properties': {'code': {'type': 'string'}},
        'required': ['code'],
    },
)
def lookup_gift_card_tool(*, code: str) -> ToolResult:
    from plugins.installed.gift_cards.services import lookup

    card = lookup(code)
    if card is None:
        raise ToolError(f'No gift card with code {code}')
    return ToolResult(
        output={
            'code': card.code,
            'state': card.state,
            'initial': str(card.initial_value.amount),
            'balance': str(card.balance.amount),
            'currency': str(card.balance.currency),
            'issued_to': card.issued_to_email or '',
        }
    )


@tool(
    name='gift_cards.set_active',
    description='Disable a gift card so it cannot be spent, or make a disabled one work again.',
    scopes=['gift_cards.write'],
    schema={
        'type': 'object',
        'properties': {'code': {'type': 'string'}, 'active': {'type': 'boolean'}},
        'required': ['code', 'active'],
    },
    requires_approval=True,
)
def set_gift_card_active_tool(*, code: str, active: bool) -> ToolResult:
    from plugins.installed.gift_cards.services import lookup

    card = lookup(code)
    if card is None:
        raise ToolError(f'No gift card with code {code}')
    card.state = 'active' if active else 'disabled'
    card.save(update_fields=['state', 'updated_at'])
    return ToolResult(
        output={'code': card.code, 'state': card.state}, display=f'Gift card {card.state}'
    )

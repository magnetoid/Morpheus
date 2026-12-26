"""ai_assistant's slice of the GDPR export and erasure."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'AIInteraction', 'AgentIntent', 'AgentRegistration'}


def _agents(customer):
    from plugins.installed.ai_assistant.models import AgentRegistration  # noqa: PLC0415

    return theirs(
        AgentRegistration.objects.all(), customer, account='owner_customer', email='owner_email'
    )


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.ai_assistant.models import AgentIntent, AIInteraction  # noqa: PLC0415

    value['ai_features.json'] = {
        'requests': list(
            AIInteraction.objects.filter(customer=customer).values(
                'interaction_type', 'input_data', 'output_data', 'created_at'
            )
        ),
        'agent_actions': list(
            AgentIntent.objects.filter(customer=customer).values(
                'kind', 'state', 'summary', 'payload', 'result', 'created_at'
            )
        ),
        'your_agents': list(_agents(customer).values('agent_id', 'owner_email', 'is_active')),
    }
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """The rows stay for the day's token count, without what was asked or answered."""
    from plugins.installed.ai_assistant.models import AgentIntent, AIInteraction  # noqa: PLC0415

    AIInteraction.objects.filter(customer=customer).update(
        input_data={}, output_data={}, error_message='', customer=None
    )
    AgentIntent.objects.filter(customer=customer).update(
        summary='', payload={}, result={}, customer=None
    )
    # An agent that acted for them stops with them.
    _agents(customer).update(owner_email=sentinel_email, is_active=False, owner_customer=None)

"""agent_core's slice of the GDPR export and erasure: chats with the store's agents.

The runs are core's rows (``core.AgentRun``), kept by the app that serves the agents.
"""

from __future__ import annotations

COVERS = {'AgentConversation', 'AgentMessage'}


def on_customer_export(value, customer=None, **kwargs):
    from core.agents.models import AgentRun  # noqa: PLC0415
    from plugins.installed.agent_core.models import AgentConversation  # noqa: PLC0415

    value['assistant_chats.json'] = {
        'conversations': [
            {
                'title': c.title,
                'agent': c.agent_name,
                'messages': list(c.messages.values('role', 'content', 'created_at')),
            }
            for c in AgentConversation.objects.filter(customer=customer).prefetch_related(
                'messages'
            )
        ],
        'questions': list(
            AgentRun.objects.filter(customer=customer).values(
                'agent_name', 'user_message', 'final_text', 'started_at'
            )
        ),
    }
    return value


def on_customer_anonymise(customer=None, **kwargs):
    """The chats go. A run stays, emptied: its tokens count toward the day's spend."""
    from core.agents.models import AgentApprovalRequest, AgentRun, AgentStep  # noqa: PLC0415
    from plugins.installed.agent_core.models import AgentConversation  # noqa: PLC0415

    AgentConversation.objects.filter(customer=customer).delete()
    runs = list(AgentRun.objects.filter(customer=customer).values_list('pk', flat=True))
    AgentStep.objects.filter(run__in=runs).update(content='', arguments={}, output={})
    AgentApprovalRequest.objects.filter(run__in=runs).update(arguments={}, note='')
    AgentRun.objects.filter(pk__in=runs).update(
        user_message='[redacted]', final_text='', session_key='', customer=None
    )

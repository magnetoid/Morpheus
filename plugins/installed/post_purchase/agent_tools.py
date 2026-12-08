"""What customers answered to the survey after an order, for Linda."""

from __future__ import annotations

from morpheus.core import ToolResult, tool


@tool(
    name='post_purchase.survey',
    description=(
        'What customers answered to the survey sent after an order (NPS): the score from -100 '
        'to 100, how many answered, the score per product, and the latest low scores with '
        'their comments. The emails themselves are switched on in the post_purchase settings.'
    ),
    scopes=['analytics.read'],
    schema={
        'type': 'object',
        'properties': {'days': {'type': 'integer', 'minimum': 1, 'maximum': 730, 'default': 90}},
    },
)
def survey_tool(*, days: int = 90) -> ToolResult:
    from plugins.installed.post_purchase import analytics

    days = max(1, min(int(days or 90), 730))
    summary = analytics.nps_summary(days)
    return ToolResult(
        output={
            'days': days,
            **summary,
            'by_product': analytics.nps_by_product(days),
            'low_scores': [
                {
                    'order': r.order.order_number,
                    'score': r.score,
                    'comment': (r.comment or '')[:500],
                    'on': r.submitted_at.isoformat(),
                }
                for r in analytics.recent_detractors()
            ],
        },
        display=f'{summary["responses"]} survey answers in {days} days',
    )

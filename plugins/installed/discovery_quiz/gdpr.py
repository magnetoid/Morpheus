"""discovery_quiz's slice of the GDPR export and erasure: quiz answers."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'QuizSubmission'}


def _answers(customer):
    from plugins.installed.discovery_quiz.models import QuizSubmission  # noqa: PLC0415

    return theirs(QuizSubmission.objects.all(), customer, email='email')


def on_customer_export(value, customer=None, **kwargs):
    value['quizzes.json'] = list(
        _answers(customer).values('quiz__title', 'email', 'answers_json', 'submitted_at')
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    _answers(customer).delete()

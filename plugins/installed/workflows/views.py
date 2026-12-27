"""Workflows dashboard — list, edit, view runs, dry-run."""

from __future__ import annotations

import json
import logging

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from core.authz import require_capability
from core.plain_errors import explain
from morpheus.app.views import staff_member_required
from plugins.installed.workflows.engine import run_workflow
from plugins.installed.workflows.models import (
    ACTION_KINDS,
    TRIGGER_CHOICES,
    Workflow,
    WorkflowRun,
)

logger = logging.getLogger('morpheus.workflows.views')


def _not_json(what: str, exc: ValueError) -> str:
    """Where the typed JSON stops making sense, for the person who typed it."""
    if isinstance(exc, json.JSONDecodeError):
        return (
            f'The {what} could not be read as JSON: look at line {exc.lineno}, '
            f'character {exc.colno}.'
        )
    return f'The {what} could not be used: {exc}.'


@staff_member_required
@require_capability('system.read')
def index(request: HttpRequest) -> HttpResponse:
    workflows = list(Workflow.objects.all())
    return render(
        request,
        'workflows/list.html',
        {
            'workflows': workflows,
            'active_nav': 'workflows',
        },
    )


@staff_member_required
@require_capability('system.write')
def workflow_form(request: HttpRequest, workflow_id=None) -> HttpResponse:
    wf = get_object_or_404(Workflow, pk=workflow_id) if workflow_id else None

    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()[:200]
        description = (request.POST.get('description') or '').strip()[:5000]
        trigger = (request.POST.get('trigger') or '').strip()[:80]
        is_active = request.POST.get('is_active') == 'on'
        condition_raw = (request.POST.get('condition') or '').strip()
        actions_raw = (request.POST.get('actions') or '').strip()

        try:
            condition = json.loads(condition_raw) if condition_raw else {}
        except json.JSONDecodeError as e:
            messages.error(request, _not_json('condition', e))
            return (
                redirect('workflows:edit', workflow_id=workflow_id)
                if wf
                else redirect('workflows:create')
            )

        try:
            actions = json.loads(actions_raw) if actions_raw else []
            if not isinstance(actions, list):
                raise ValueError('the actions must be a list: [ … ]')
        except ValueError as e:
            messages.error(request, _not_json('actions', e))
            return (
                redirect('workflows:edit', workflow_id=workflow_id)
                if wf
                else redirect('workflows:create')
            )

        if not (name and trigger):
            messages.error(request, 'Name and trigger are required.')
        else:
            data = {
                'name': name,
                'description': description,
                'trigger': trigger,
                'condition': condition,
                'actions': actions,
                'is_active': is_active,
            }
            try:
                if wf is None:
                    wf = Workflow.objects.create(**data)
                else:
                    for k, v in data.items():
                        setattr(wf, k, v)
                    wf.save()
                messages.success(request, f'Saved workflow "{wf.name}".')
                return redirect('workflows:index')
            except Exception as e:  # noqa: BLE001
                messages.error(request, explain(e, 'Could not save the workflow'))

    return render(
        request,
        'workflows/edit.html',
        {
            'workflow': wf,
            'triggers': TRIGGER_CHOICES,
            'action_kinds': ACTION_KINDS,
            'condition_str': json.dumps(wf.condition, indent=2) if wf and wf.condition else '',
            'actions_str': json.dumps(wf.actions, indent=2) if wf and wf.actions else '[]',
            'active_nav': 'workflows',
        },
    )


@staff_member_required
@require_capability('system.read')
def runs(request: HttpRequest, workflow_id) -> HttpResponse:
    wf = get_object_or_404(Workflow, pk=workflow_id)
    rows = list(WorkflowRun.objects.filter(workflow=wf).order_by('-created_at')[:100])
    return render(
        request,
        'workflows/runs.html',
        {
            'workflow': wf,
            'runs': rows,
            'active_nav': 'workflows',
        },
    )


@staff_member_required
@require_capability('system.write')
def dry_run_view(request: HttpRequest, workflow_id) -> HttpResponse:
    """Dry-run a workflow against a sample payload pasted into the form.

    Useful for verifying conditions before flipping the switch on a
    workflow that fires on every order.
    """
    wf = get_object_or_404(Workflow, pk=workflow_id)
    result = None
    payload_str = ''
    if request.method == 'POST':
        payload_str = (request.POST.get('payload') or '').strip()
        try:
            payload = json.loads(payload_str) if payload_str else {}
            run = run_workflow(wf, payload, dry_run=True)
            result = {
                'state': run.state,
                'actions_taken': run.actions_taken,
                'error': run.error,
                'duration_ms': run.duration_ms,
            }
        except json.JSONDecodeError as e:
            messages.error(request, _not_json('sample data', e))
        except Exception as e:  # noqa: BLE001
            messages.error(request, explain(e, 'The test run stopped'))
    return render(
        request,
        'workflows/test.html',
        {
            'workflow': wf,
            'payload_str': payload_str
            or '{\n  "order": {"total": 100, "payment_status": "paid"}\n}',
            'result': result,
            'active_nav': 'workflows',
        },
    )


@staff_member_required
@require_capability('system.write')
def delete(request: HttpRequest, workflow_id) -> HttpResponse:
    wf = get_object_or_404(Workflow, pk=workflow_id)
    if request.method == 'POST':
        name = wf.name
        wf.delete()
        messages.success(request, f'Deleted workflow "{name}".')
    return redirect('workflows:index')

"""Assistant persistence models — DB-backed conversation history."""

# Pre-existing legacy models lack __str__ (DJ008); to_skill() uses lazy imports
# (PLC0415/I001) to avoid an agents↔assistant import cycle.
# ruff: noqa: DJ008, PLC0415, I001

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.db import models


class AssistantConversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=120, unique=True, db_index=True)
    title = models.CharField(max_length=200, blank=True)
    # The staff member whose chat this is — every read and write of a chat is
    # checked against it. Rows from before chats (the one `user:<pk>` thread)
    # are backfilled by migration 0015; other keys stay unowned.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='linda_chats',
    )
    archived = models.BooleanField(default=False, db_index=True)
    # When its owner last had it on screen (core/assistant/followup.py): an answer
    # stored after this was not seen, and may be emailed to them.
    seen_at = models.DateTimeField(null=True, blank=True)
    # The newest answer already emailed to its owner.
    emailed_at = models.DateTimeField(null=True, blank=True)
    # An email queued and not yet sent: when it was queued, and what ``emailed_at``
    # becomes once EMAIL_DELIVERED says it went out.
    email_queued_at = models.DateTimeField(null=True, blank=True)
    email_queued_through = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ['-updated_at']

    @property
    def is_automation(self) -> bool:
        """A scheduled automation's chat, written by its runs; nobody types in it."""
        from core.assistant.gates import is_automation_key

        return is_automation_key(self.key)

    def cost_summary(self) -> dict:
        """Tokens + estimated USD cost for this conversation (dashboard display,
        not billing). Sums per-message tokens, priced by each message's model;
        ``cached_tokens`` is the part of the prompt tokens served from the
        provider's cache, which costs less."""
        from django.db.models import Sum

        from core.agents.pricing import estimate_cost

        sums = {'p': Sum('prompt_tokens'), 'c': Sum('completion_tokens'), 'k': Sum('cached_tokens')}
        agg = self.messages.aggregate(**sums)
        prompt = agg['p'] or 0
        completion = agg['c'] or 0
        cost = 0.0
        for row in self.messages.exclude(model='').values('model').annotate(**sums):
            cost += estimate_cost(row['model'], row['p'] or 0, row['c'] or 0, row['k'] or 0)
        return {
            'prompt_tokens': prompt,
            'completion_tokens': completion,
            'cached_tokens': agg['k'] or 0,
            'total_tokens': prompt + completion,
            'cost_usd': round(cost, 4),
        }


class AssistantMessage(models.Model):
    ROLE_CHOICES = [
        ('user', 'User'),
        ('assistant', 'Assistant'),
        ('system', 'System'),
        ('tool', 'Tool'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        AssistantConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField(blank=True)
    tool_name = models.CharField(max_length=200, blank=True)
    tool_args = models.JSONField(default=dict, blank=True)
    tool_output = models.JSONField(default=dict, blank=True)
    # Token accounting for cost display (set on the final assistant message).
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    # Of prompt_tokens, those the provider served from its prompt cache (cheaper).
    cached_tokens = models.PositiveIntegerField(default=0, db_default=0)
    model = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['conversation', 'created_at']


class LindaMemory(models.Model):
    """Cross-session memory for Linda. One row per remembered fact.

    Linda reads up to ~50 entries at the top of every turn (injected as
    a compact list into the system context) and writes via the
    `memory.remember` tool. Free-text key + value, scoped to keep
    seasonal/audience-specific notes from leaking across contexts.
    """

    SCOPE_CHOICES = [
        ('merchant', 'Merchant preference'),
        ('customer-segment', 'Customer segment'),
        ('seasonal', 'Seasonal / time-bound'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope = models.CharField(
        max_length=24,
        choices=SCOPE_CHOICES,
        default='merchant',
        db_index=True,
    )
    key = models.CharField(max_length=160, db_index=True)
    value = models.TextField()
    source = models.CharField(
        max_length=40,
        blank=True,
        default='',
        help_text="Free-text source tag — 'user-told' / 'inferred' / etc.",
    )
    # Semantic vector of "key: value" (core.embeddings.embed). Enables
    # similarity recall beyond substring matching; empty until embedded
    # (write path + backfill_memory_embeddings). Recall falls back to keyword.
    embedding = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ['-updated_at']
        unique_together = [('scope', 'key')]
        indexes = [models.Index(fields=['scope', '-updated_at'])]

    def __str__(self) -> str:
        return f'LindaMemory[{self.scope}.{self.key}]'

    def relevance_score(self, *, half_life_days: float = 60.0) -> float:
        """Exponential temporal decay weighted by source confidence.

        Half-life of 60 days means a fact decays to half its initial
        relevance after two months — long enough that "user told me last
        month" stays sticky, short enough that "I inferred this Tuesday"
        loses weight by autumn.

        Confidence cheat-sheet (no migration needed; derived from
        ``source``):
          - 'user-told' / 'merchant-told'  → 1.0  (high signal)
          - 'inferred' / 'auto'            → 0.6  (model-derived)
          - anything else                  → 0.8  (neutral)
        """
        import math
        from django.utils import timezone

        src = (self.source or '').lower()
        if 'told' in src:
            confidence = 1.0
        elif src in ('inferred', 'auto', 'auto-inferred'):
            confidence = 0.6
        else:
            confidence = 0.8
        age_days = (timezone.now() - self.updated_at).total_seconds() / 86400.0
        return confidence * math.exp(-age_days / max(half_life_days, 1.0))


class AssistantBriefing(models.Model):
    """Linda's daily morning briefing — one row per day.

    Produced by ``core.assistant.briefing.run_daily_briefing`` (beat, 06:00
    UTC): a read-only Worker reviews the last 24h and returns a short
    narrative plus up to 3 delegable actions. Rendered on the dashboard home
    when Settings → General → *Linda's daily briefing* is on. Distinct from
    Linda's Pulse (rule-based alert cards in ai_assistant) — see
    docs/plans/linda-self-learning-2026-07.md.
    """

    STATUS_CHOICES = [
        ('ok', 'OK'),
        ('failed', 'Failed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    date = models.DateField(unique=True, db_index=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='ok')
    body = models.TextField(blank=True)  # plain-text narrative (bullet lines)
    actions = models.JSONField(default=list, blank=True)  # [{label, prompt}]
    error = models.CharField(max_length=500, blank=True)
    provider = models.CharField(max_length=40, blank=True)
    model = models.CharField(max_length=100, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'assistant'
        ordering = ['-date']

    def __str__(self) -> str:
        return f'AssistantBriefing({self.date}/{self.status})'


class JanusLearning(models.Model):
    """One file of what Janus, Linda's engine, has learned.

    Janus keeps what it learns as files in its home directory, and a home is a
    temp dir that every redeploy wipes. These rows are the durable copy, so the
    learning survives on any host without a disk volume. The sync logic lives in
    ``core/assistant/janus_learning.py``.
    """

    KIND_CHOICES = [
        ('memory', 'Memory notes'),
        ('journal', 'Memory journal'),
        ('skill', 'Skill file'),
        ('lesson', 'Lessons'),
    ]

    # '' is the whole store; 'user:<pk>' is one staff member (only USER.md, what
    # Janus knows about the person it is talking to).
    scope = models.CharField(max_length=64, blank=True, default='', db_index=True)
    # Relative to the Janus home, e.g. 'memories/MEMORY.md'.
    path = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, db_index=True)
    content = models.TextField()
    # The conversation whose turn last wrote this file.
    conversation_key = models.CharField(max_length=120, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'assistant'
        ordering = ['scope', 'path']
        constraints = [
            models.UniqueConstraint(
                fields=['scope', 'path'], name='assistant_janus_learning_scope_path'
            )
        ]

    def __str__(self) -> str:
        return f'JanusLearning({self.scope or "store"}:{self.path})'


class CodeProposal(models.Model):
    """A technical report Janus wrote about a defect in Morpheus's own code.

    Words, never a patch (owner, 2026-10-13): what is wrong, where, and how it was or
    could be fixed. A superuser reviews it on the AI → Reports page and may send it to
    the Morpheus project, which opens a pre-filled GitHub issue in their own browser,
    under their own account: the store holds no token and nothing leaves until a
    person submits it. Maintainers decide how core is patched. Filed with
    ``reports.file`` (core/assistant/tools/reports.py). The name and table are kept
    from the self-coding loop retired in v0.65.0, which had 0 rows on every store.
    """

    STATUS_CHOICES = [
        ('new', 'New'),
        ('sent', 'Sent'),
        ('dismissed', 'Dismissed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    # Where the defect lives: a module, a file or a dashboard page.
    area = models.CharField(max_length=300, blank=True)
    problem = models.TextField()
    fix = models.TextField(blank=True)
    morpheus_version = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='new', db_index=True)
    conversation_key = models.CharField(max_length=120, blank=True)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    sent_by = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'assistant'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'CodeProposal({self.title[:40]}/{self.status})'


class OpsProposal(models.Model):
    """A staged *business-level* change (price edit, SEO meta fill, …) awaiting
    merchant approval — the generic propose→preview→approve→apply artifact
    (staged-changes design 2026-07-05, generalizing ADR-0028's propose-only
    queue). Distinct from CodeProposal (Janus's reports on core code) and
    SiRecommendation (code-quality findings): OpsProposal stages *data*
    changes, described field-by-field in ``changes`` and applied via
    ContentType resolution so core never imports plugin models.
    """

    STATUS_CHOICES = [
        ('proposed', 'Proposed'),
        ('approved', 'Approved'),
        ('applied', 'Applied'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
        ('failed', 'Failed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.CharField(
        max_length=80, db_index=True
    )  # 'routine:<name>' | 'skill:<name>' | 'chat'
    # AgentRun lives in core since ADR 0034 (same table; string ref avoids an
    # import cycle at load).
    agent_run = models.ForeignKey(
        'core.AgentRun',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ops_proposals',
    )
    kind = models.CharField(max_length=40, db_index=True)  # 'product.update' | 'seo.meta' | …
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True)  # the agent's rationale
    # GenericFK to the object being changed (nullable for multi-object proposals).
    target_ct = models.ForeignKey(
        'contenttypes.ContentType',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    target_id = models.CharField(max_length=64, blank=True)  # str so UUID and int pks both fit
    target = GenericForeignKey('target_ct', 'target_id')
    changes = models.JSONField(
        default=list, blank=True
    )  # [{object: '<app>.<model>:<pk>', field, old, new}]
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='proposed', db_index=True
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='approved_ops_proposals',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    apply_error = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)  # stale proposals auto-expire
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'assistant'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'OpsProposal({self.kind}/{self.status})'

    def _changes(self) -> list[dict]:
        """The staged changes that are changes: ``changes`` is stored JSON, so a
        row written by hand may hold anything."""
        stored = self.changes if isinstance(self.changes, list) else []
        return [change for change in stored if isinstance(change, dict)]

    def reject(self) -> bool:
        """Turn a proposal down. True when this call did it; False when it was
        no longer 'proposed' (applied, rejected or expired meanwhile), which a
        rejection must not overwrite."""
        from django.utils import timezone

        mine = (
            type(self)
            .objects.filter(pk=self.pk, status='proposed')
            .update(status='rejected', updated_at=timezone.now())
        )
        self.refresh_from_db(fields=['status'])
        return bool(mine)

    def capabilities_needed(self) -> list[str]:
        """The dashboard capabilities a person needs to apply this proposal: the
        write capability of each app whose rows it changes, as the role tiers
        name it (``gates.CAPABILITY_FOR_SCOPE``), and ``system.write`` for an app
        Linda's profile has no write scope for."""
        from core.assistant import gates

        known = {
            gates.CAPABILITY_FOR_SCOPE.get(scope, scope)
            for scope in gates.LINDA_SCOPES
            if scope.endswith('.write')
        }
        needed: list[str] = []
        for change in self._changes():
            app_label = str(change.get('object', '')).partition('.')[0]
            capability = f'{app_label}.write'
            capability = gates.CAPABILITY_FOR_SCOPE.get(capability, capability)
            if capability not in known:
                capability = 'system.write'
            if capability not in needed:
                needed.append(capability)
        return needed

    def approve(self, user) -> bool:
        """A staff member approves the proposal. Fails closed.

        Staff suffices while roles are not enforced (ops proposals run through
        class-allowlisted data rails, they don't land code). While they are, the
        person needs the capability for each app the proposal changes, as for the
        same change on the dashboard. Returns True on approve; False if the
        proposal had expired (status flips to 'expired'). Raises PermissionError
        for a person who may not approve it and ValueError when it is no longer
        'proposed': the status is swapped in the database, so of two clicks on
        Approve only one goes on to apply (the second used to find every change
        drifted and overwrite 'applied' with 'failed').
        """
        from django.utils import timezone

        from core import authz

        if user is None or not getattr(user, 'is_staff', False):
            raise PermissionError('only staff may approve an ops proposal')
        for capability in self.capabilities_needed():
            if not authz.check(user, capability, target=f'ops_proposal/{self.pk}'):
                raise PermissionError(
                    f'Your role does not allow this change (it needs {capability}).'
                )
        now = timezone.now()
        expired = self.expires_at is not None and self.expires_at < now
        fields = (
            {'status': 'expired'}
            if expired
            else {'status': 'approved', 'approved_by': user, 'approved_at': now}
        )
        mine = (
            type(self)
            .objects.filter(pk=self.pk, status='proposed')
            .update(updated_at=now, **fields)
        )
        if not mine:
            self.refresh_from_db(fields=['status'])
            raise ValueError(f'cannot approve an ops proposal in status {self.status!r}')
        for name, value in fields.items():
            setattr(self, name, value)
        return not expired

    def apply(self, user=None) -> dict:
        """Apply each staged change, fail-soft per change. Never raises.

        Per change: resolve ``object`` ('<app_label>.<model>:<pk>') via
        ContentType; skip + report rows whose live value drifted from ``old``;
        otherwise set the field, save, and record a core.audit entry. Status
        flips to 'applied' if ANYTHING applied (partial success), 'failed' if
        nothing did.

        Returns ``{'applied': N, 'skipped': [...], 'errors': [...]}``.
        """
        from django.contrib.contenttypes.models import ContentType
        from django.utils import timezone

        from core.audit.services import record

        if self.status not in ('proposed', 'approved'):
            return {
                'applied': 0,
                'skipped': [],
                'errors': [{'error': f'cannot apply an ops proposal in status {self.status!r}'}],
            }

        applied = 0
        skipped: list[dict] = []
        errors: list[dict] = []
        for change in self._changes():
            ref = str(change.get('object', ''))
            field = str(change.get('field', ''))
            try:
                label, _, pk = ref.partition(':')
                app_label, _, model_name = label.partition('.')
                if not (app_label and model_name and pk and field):
                    raise ValueError(f'malformed change {change!r}')
                ct = ContentType.objects.get(app_label=app_label, model=model_name.lower())
                model = ct.model_class()
                if model is None:
                    raise LookupError(f'model for {label!r} is not installed')
                obj = model.objects.get(pk=pk)
                live = getattr(obj, field)
                old = change.get('old')
                if live != old and str(live) != str(old):
                    skipped.append(
                        {'object': ref, 'field': field, 'reason': 'drifted', 'live': str(live)}
                    )
                    continue
                setattr(obj, field, change.get('new'))
                obj.save(update_fields=[field])
                applied += 1
                record(
                    event_type='assistant.ops_proposal.change_applied',
                    actor=user,
                    target=ref,
                    metadata={
                        'proposal': str(self.pk),
                        'kind': self.kind,
                        'source': self.source,
                        'field': field,
                        'old': change.get('old'),
                        'new': change.get('new'),
                    },
                )
            except Exception as exc:  # fail-soft per change — apply() never raises
                errors.append({'object': ref, 'field': field, 'error': str(exc)})

        if applied:
            self.status = 'applied'
            self.applied_at = timezone.now()
            self.apply_error = ''
        else:
            self.status = 'failed'
            problems = [e['error'] for e in errors] + [
                f'{s["object"]}: {s["reason"]}' for s in skipped
            ]
            self.apply_error = '; '.join(problems) or 'no changes to apply'
        self.save(update_fields=['status', 'applied_at', 'apply_error', 'updated_at'])
        return {'applied': applied, 'skipped': skipped, 'errors': errors}

"""The Janus settings form."""

from __future__ import annotations

from urllib.parse import urlparse

from django import forms

from core.assistant import janus_settings

_PROVIDER_LABELS = {
    'openai': 'OpenAI',
    'anthropic': 'Anthropic',
    'gemini': 'Google Gemini',
    'deepseek': 'DeepSeek',
    'grok': 'xAI Grok',
    'qwen': 'Qwen Cloud',
    'openrouter': 'OpenRouter',
}


def _provider_choices() -> list[tuple[str, str]]:
    from core.assistant.janus_engine import pinnable_providers

    return [('', 'Choose a provider')] + [
        (name, _PROVIDER_LABELS.get(name, name)) for name in pinnable_providers()
    ]


#: What an empty box means, for each tuning option.
TUNING_DEFAULTS = {
    'answer_style': 'standard',
    'api_retries': janus_settings.DEFAULT_API_RETRIES,
    'context_length': 0,
    'compress_at_percent': janus_settings.DEFAULT_COMPRESS_AT,
    'fresh_start_tokens': janus_settings.DEFAULT_FRESH_START_TOKENS,
    'memory_chars': janus_settings.DEFAULT_MEMORY_CHARS,
    'profile_chars': janus_settings.DEFAULT_PROFILE_CHARS,
}


class JanusSettingsForm(forms.Form):
    enabled = forms.BooleanField(required=False)
    model_source = forms.ChoiceField(
        choices=[('store', "Use the store's AI provider"), ('custom', 'Pin a provider for Janus')]
    )
    provider = forms.ChoiceField(required=False)
    model = forms.CharField(required=False, max_length=100)
    base_url = forms.CharField(required=False, max_length=300)
    # Write-only: never rendered back, and blank keeps the stored key.
    api_key = forms.CharField(
        required=False, max_length=500, widget=forms.PasswordInput(render_value=False)
    )
    clear_api_key = forms.BooleanField(required=False)
    max_tool_turns = forms.IntegerField(min_value=1, max_value=janus_settings.MAX_TOOL_TURNS)
    turn_timeout_s = forms.IntegerField(
        min_value=janus_settings.MIN_TURN_TIMEOUT_S, max_value=janus_settings.MAX_TURN_TIMEOUT_S
    )
    extra_instructions = forms.CharField(
        required=False,
        max_length=janus_settings.MAX_EXTRA_INSTRUCTIONS,
        widget=forms.Textarea(attrs={'rows': 6}),
    )
    bundled_skills = forms.BooleanField(required=False)
    learning = forms.BooleanField(required=False)
    web_search = forms.BooleanField(required=False)
    email_unseen_answers = forms.BooleanField(required=False)
    # Backups for when the main provider fails a call, in provider-list order.
    auto_fallback = forms.BooleanField(required=False)
    fallback_providers = forms.MultipleChoiceField(required=False)
    reasoning_effort = forms.ChoiceField(
        choices=[
            ('low', 'Quick — best for everyday questions'),
            ('medium', 'Balanced'),
            ('high', 'Thorough — slower, for tricky analysis'),
        ]
    )
    tool_search = forms.ChoiceField(
        choices=[
            ('off', 'All at once — every store tool goes with each step'),
            ('on', 'When needed — Linda looks up the tool she needs'),
        ]
    )

    answer_style = forms.ChoiceField(
        required=False,
        choices=[(key, label) for key, (label, _) in janus_settings.ANSWER_STYLES.items()],
    )
    # A blank box means the default (clean() fills it in).
    api_retries = forms.IntegerField(
        required=False, min_value=1, max_value=janus_settings.MAX_API_RETRIES
    )
    context_length = forms.IntegerField(
        required=False, min_value=0, max_value=janus_settings.MAX_CONTEXT_LENGTH
    )
    compress_at_percent = forms.IntegerField(
        required=False,
        min_value=janus_settings.MIN_COMPRESS_AT,
        max_value=janus_settings.MAX_COMPRESS_AT,
    )
    fresh_start_tokens = forms.IntegerField(
        required=False, min_value=0, max_value=janus_settings.MAX_FRESH_START_TOKENS
    )
    memory_chars = forms.IntegerField(
        required=False,
        min_value=janus_settings.DEFAULT_MEMORY_CHARS,
        max_value=janus_settings.MAX_MEMORY_CHARS,
    )
    profile_chars = forms.IntegerField(
        required=False,
        min_value=janus_settings.DEFAULT_PROFILE_CHARS,
        max_value=janus_settings.MAX_PROFILE_CHARS,
    )

    def __init__(self, *args, has_stored_key: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_stored_key = has_stored_key
        self.fields['provider'].choices = _provider_choices()
        self.fields['fallback_providers'].choices = _provider_choices()[1:]

    def clean_fallback_providers(self) -> list[str]:
        picked = set(self.cleaned_data.get('fallback_providers') or [])
        return [name for name, _ in _provider_choices()[1:] if name in picked]

    def clean_context_length(self) -> int:
        tokens = self.cleaned_data.get('context_length') or 0
        if 0 < tokens < janus_settings.MIN_CONTEXT_LENGTH:
            raise forms.ValidationError(
                f'Linda needs a model that holds at least {janus_settings.MIN_CONTEXT_LENGTH:,} '
                'tokens. Leave this empty to let her work it out.'
            )
        return tokens

    def clean_fresh_start_tokens(self) -> int | None:
        tokens = self.cleaned_data.get('fresh_start_tokens')
        if tokens and tokens < janus_settings.MIN_FRESH_START_TOKENS:
            raise forms.ValidationError(
                f'Use 0 for never, or at least {janus_settings.MIN_FRESH_START_TOKENS:,} tokens: '
                'below that a chat would start over after almost every answer.'
            )
        return tokens

    def clean_model(self) -> str:
        model = (self.cleaned_data.get('model') or '').strip()
        if any(ch.isspace() for ch in model):
            raise forms.ValidationError('A model name has no spaces.')
        return model

    def clean_base_url(self) -> str:
        url = (self.cleaned_data.get('base_url') or '').strip()
        if url:
            parsed = urlparse(url)
            if parsed.scheme not in ('http', 'https') or not parsed.netloc:
                raise forms.ValidationError('Use a full http:// or https:// address.')
        return url

    def clean(self) -> dict:
        data = super().clean()
        for key, default in TUNING_DEFAULTS.items():
            if key in data and data[key] in (None, ''):
                data[key] = default
        if data.get('model_source') == 'custom':
            from core.agents.pricing import is_priced

            if not data.get('provider'):
                self.add_error('provider', 'Choose the provider Janus should use.')
            if not data.get('model'):
                self.add_error('model', 'Enter the model Janus should use.')
            elif not is_priced(data['model']):
                # The picker and the backups skip unpriced models already; a
                # pinned one would run with the spend cap seeing $0 per turn.
                self.add_error(
                    'model',
                    'Morpheus has no price for this model, so the daily spend cap could not '
                    'see it. Pick a priced model, or add this one to core/agents/pricing.py.',
                )
            keeps_key = self.has_stored_key and not data.get('clear_api_key')
            if not data.get('api_key') and not keeps_key:
                self.add_error('api_key', 'Enter an API key for this provider.')
        return data

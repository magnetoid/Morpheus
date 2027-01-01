"""Morpheus's contract with Janus: everything Linda's integration relies on.

Run it with the Python of the Janus install being checked::

    /opt/janus/bin/python -I core/assistant/janus_contract.py

It imports that install's modules and reads its source, prints a JSON report and
exits 1 when a required check fails. It proves names, not behaviour: the
conformance suite (core/assistant/tests/conformance) runs the real Janus. Four
callers:

* CI's ``janus-conformance`` job, on the pinned Janus, before that suite;
* the ``janus-bump`` workflow, on the newest Janus, before it proposes moving
  the pin (.github/workflows/janus-bump.yml);
* the Docker build, which fails when the pinned Janus breaks it, or installs
  ``JANUS_KNOWN_GOOD`` instead when that names another commit (the report then
  says which ref it fell back from), so an image never ships an incompatible
  engine;
* the Janus settings page, which shows the report the build recorded.

Standard library only, and no Morpheus imports: it runs inside Janus's venv.
Every expectation mirrors core/assistant/janus_engine.py and its leaves
(janus_home.py writes the config), and
core/assistant/tests/test_janus_contract.py keeps them in step.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Toolsets a turn may load, and the only tools each may hold. These are the
# tools reviewed for the boundary in janus_engine.py: a toolset that grows a
# tool upstream fails the contract instead of reaching Linda unreviewed.
TOOLSETS = {
    'skills': {'skills_list', 'skill_view', 'skill_manage'},
    'todo': {'todo'},
    'session_search': {'session_search'},
    'search': {'web_search'},
    'memory': {
        'memory',
        'recall_memory',
        'recall_lessons',
        'pin_agreement',
        'recall_agreements',
        'propose_plan',
    },
}

# Hook events the chat subscribes to (core.assistant.activity.HOOK_EVENTS): the
# steps, the plan, the words between tool calls, token use and provider retries.
HOOK_EVENTS = ('pre_tool_call', 'post_tool_call', 'post_api_request', 'api_request_error')

# Config keys janus_home.py writes, each with a pattern Janus's source must still
# contain, as proof that something reads the key. A key nothing reads is a
# setting silently ignored, and several of these are safety settings.
CONFIG_KEYS = {
    'security.tirith_enabled': r'tirith_enabled',
    'agent.max_turns': r'max_turns',
    'agent.reasoning_effort': r'reasoning_effort',
    'agent.api_max_retries': r'api_max_retries',
    'model.context_length': r'_model_cfg\.get\(\s*["\']context_length["\']',
    'agent.tool_use_enforcement': r'get\(\s*["\']tool_use_enforcement["\']',
    'agreements.enabled': r'get\(\s*["\']agreements["\']',
    'agent.task_completion_guidance': r'get\(\s*["\']task_completion_guidance["\']',
    # Read through `_compression_cfg` until 44b6e4d1, through `section` since the split
    # of init_agent (496ccd49). Only the float() of it is the engine's own reading.
    'compression.threshold': (
        r'float\(\s*(?:_compression_cfg|section)\.get\(\s*["\']threshold["\']'
    ),
    'memory.memory_char_limit': r'get\(\s*["\']memory_char_limit["\']',
    'memory.user_char_limit': r'get\(\s*["\']user_char_limit["\']',
    'mcp_servers.*.supports_parallel_tool_calls': r'supports_parallel_tool_calls',
    'skills.guard_agent_created': r'guard_agent_created',
    'skills.inline_shell': r'inline_shell',
    'skills.creation_nudge_interval': r'creation_nudge_interval',
    'skills.external_dirs': r'external_dirs',
    'curator.enabled': r'get\(\s*["\']curator["\']',
    'memory.memory_enabled': r'memory_enabled',
    'memory.user_profile_enabled': r'user_profile_enabled',
    'memory.nudge_interval': r'[^_]nudge_interval',
    'web.backend': r'get\(\s*["\']backend["\']',
    # Off, an empty reply prints "(empty)" instead of an explainer that exits 0.
    'display.turn_completion_explainer': r'turn_completion_explainer',
    'hooks_auto_accept': r'hooks_auto_accept',
    'fallback_providers': r'fallback_providers',
    # Morpheus switches MCP resources and prompts off: the store serves tools only.
    'mcp_servers.*.tools.resources': r'get\(\s*["\']resources["\']',
    'mcp_servers.*.tools.prompts': r'get\(\s*["\']prompts["\']',
    # Always written, so no turn sizes the context from OpenRouter (Janus's auto).
    'tools.tool_search.enabled': r'get\(\s*["\']tool_search["\']\s*\)',
}

# Environment variables and home files the engine and its leaves rely on.
NAMES = {
    'env JANUS_HOME': r'JANUS_HOME',
    'env JANUS_EPHEMERAL_SYSTEM_PROMPT': r'JANUS_EPHEMERAL_SYSTEM_PROMPT',
    'env JANUS_YOLO_MODE': r'JANUS_YOLO_MODE',
    'home SOUL.md': r'SOUL\.md',
    'home .no-bundled-skills': r'\.no-bundled-skills',
    'quiet mode prints session_id to stderr': r'session_id: \{[^}]*\}["\'],\s*file=sys\.stderr',
    # Either wording janus_sessions._LOST_SESSION_RE knows; the conformance suite proves which
    # one a turn gets.
    'a lost session is named': r'Session not found|No session found matching',
    # With tool search on, Linda's prompt names these bridge tools (prompts.py)
    # and the chat labels them (activity.py).
    'bridge tool tool_search': r'TOOL_SEARCH_NAME\s*=\s*["\']tool_search["\']',
    'bridge tool tool_describe': r'TOOL_DESCRIBE_NAME\s*=\s*["\']tool_describe["\']',
    'bridge tool tool_call': r'TOOL_CALL_NAME\s*=\s*["\']tool_call["\']',
}

# `janus chat` options every turn passes.
CHAT_FLAGS = ('-q', '-Q', '-t', '--resume', '--source', '--provider', '-m')

# Columns read from the home's state.db (usage, recovered replies).
STATE_COLUMNS = {
    'sessions': (
        'id',
        'source',
        'model',
        'parent_session_id',
        'started_at',
        'input_tokens',
        'output_tokens',
        'cache_read_tokens',
        'cache_write_tokens',
        'reasoning_tokens',
        'estimated_cost_usd',
        'api_call_count',
    ),
    'messages': ('id', 'session_id', 'role', 'content', 'timestamp'),
}

# Shown, never required: the step display and notice stripping degrade quietly,
# and a lost install stamp only brings back an update check nothing shows.
SOFT_NAMES = {
    'notice "Reached maximum iterations"': r'Reached maximum iterations',
    'notice "All API retries exhausted"': r'All API retries exhausted',
    'home .install_method': r'["\']\.install_method["\']',
    'a docker install skips the update check': (
        r'detect_install_method\(\)\s*==\s*["\']docker["\']'
    ),
    # An older fallback Janus without these works the same and sends more tokens.
    'config agent.embedded': r'get\(\s*["\']embedded["\']',
    'config tools.tool_search.defer': r'get\(\s*["\']defer["\']',
    # The progress hook shows how much of a turn's prompt came from the cache.
    'hook usage cache_read_tokens': r'cache_read_tokens:\s*int\s*=\s*0',
}

_SOURCE_PACKAGES = ('agent', 'tools', 'janus_cli')
_SOURCE_MODULES = (
    'cli.py',
    'run_agent.py',
    'janus_state.py',
    'janus_constants.py',
    'model_tools.py',
    'toolsets.py',
)


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []
        self.notes: list[str] = []

    def check(self, name: str, ok: bool, detail: str = '', *, required: bool = True) -> None:
        self.checks.append({'name': name, 'ok': bool(ok), 'required': required, 'detail': detail})

    @property
    def ok(self) -> bool:
        return all(c['ok'] for c in self.checks if c['required'])


def _source_root() -> Path | None:
    try:
        import toolsets  # noqa: PLC0415 — Janus's module, in Janus's venv
    except Exception:  # noqa: BLE001
        return None
    return Path(toolsets.__file__).resolve().parent


def _sources(root: Path) -> list[str]:
    texts = []
    files = [root / m for m in _SOURCE_MODULES]
    for package in _SOURCE_PACKAGES:
        files.extend(sorted((root / package).rglob('*.py')))
    for path in files:
        try:
            texts.append(path.read_text(encoding='utf-8', errors='ignore'))
        except OSError:
            continue
    return texts


def _found(texts: list[str], pattern: str) -> bool:
    rx = re.compile(pattern)
    return any(rx.search(t) for t in texts)


def _check_toolsets(report: Report) -> None:
    try:
        import toolsets  # noqa: PLC0415

        known = toolsets.TOOLSETS
    except Exception as e:  # noqa: BLE001
        report.check('toolsets load', False, str(e)[:200])
        return
    for name, allowed in TOOLSETS.items():
        entry = known.get(name)
        if not isinstance(entry, dict):
            report.check(f'toolset {name}', False, 'missing')
            continue
        tools = set(entry.get('tools') or [])
        extra = sorted(tools - allowed)
        nested = entry.get('includes') or []
        detail = ', '.join(f'+{t}' for t in extra) or (
            'includes ' + ', '.join(nested) if nested else ''
        )
        report.check(f'toolset {name}', bool(tools) and not extra and not nested, detail)
        # A reviewed tool that is gone breaks the skills and prompt lines naming it.
        lost = sorted(allowed - tools)
        report.check(f'toolset {name} keeps its tools', not lost, ', '.join(f'-{t}' for t in lost))


def _check_hooks(report: Report) -> None:
    try:
        from agent.shell_hooks import iter_configured_hooks  # noqa: PLC0415
        from janus_cli.plugins import VALID_HOOKS  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        report.check('tool hooks', False, str(e)[:200])
        return
    events = set(HOOK_EVENTS)
    unknown = sorted(events - set(VALID_HOOKS))
    report.check('tool hook events', not unknown, ', '.join(unknown))
    entry = {'command': 'python hook.py progress.jsonl', 'timeout': 5, 'on_failure': 'warn'}
    cfg = {'hooks': {e: [entry] for e in events}}
    try:
        specs = list(iter_configured_hooks(cfg))
        parsed = {s.event for s in specs}
    except Exception as e:  # noqa: BLE001
        specs, parsed, detail = [], set(), str(e)[:200]
    else:
        detail = ''
    report.check('tool hooks parse from config', parsed == events, detail)
    # The hooks are a display (core.assistant.activity): a failed one must never veto
    # a step. A Janus without the on_failure policy lets every call through.
    blocking = sorted(s.event for s in specs if getattr(s, 'on_failure', 'warn') == 'block')
    report.check('tool hooks fail open', not blocking, ', '.join(blocking))


def _check_state(report: Report, texts: list[str]) -> None:
    for table, columns in STATE_COLUMNS.items():
        body = ''
        for t in texts:
            m = re.search(rf'CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);', t, re.S)
            if m:
                body = m.group(1)
                break
        missing = [c for c in columns if not re.search(rf'^\s*{c}\s', body, re.M)]
        report.check(f'state.db {table} columns', bool(body) and not missing, ', '.join(missing))


def _check_cli(report: Report, janus: Path) -> None:
    if not janus.is_file():
        report.check('janus chat options', False, f'no {janus}')
        return
    with tempfile.TemporaryDirectory() as home:
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': home, 'JANUS_HOME': home}
        try:
            proc = subprocess.run(  # noqa: S603 — the install's own entry point
                [str(janus), 'chat', '--help'],
                capture_output=True,
                text=True,
                timeout=120,
                env=env,
                check=False,
            )
            text = proc.stdout + proc.stderr
        except (OSError, subprocess.SubprocessError) as e:
            report.check('janus chat options', False, str(e)[:200])
            return
    # Help that prints and then fails means the CLI cannot start a turn either.
    report.check(
        'janus chat --help exits 0',
        proc.returncode == 0,
        f'exit {proc.returncode}' if proc.returncode else '',
    )
    missing = [
        f
        for f in CHAT_FLAGS
        if not re.search(rf'(^|[\s,\[]){re.escape(f)}([\s,=\]]|$)', text, re.M)
    ]
    report.check('janus chat options', not missing, ', '.join(missing))


_IMPORTS = (
    ('mcp', 'store tools over MCP'),
    ('anthropic', 'Claude models'),
    ('ddgs', 'web search'),
    ('primp', "web search's HTTP client (pinned beside ddgs)"),
)


def _check_imports(report: Report) -> None:
    for module, why in _IMPORTS:
        try:
            __import__(module)
        except Exception as e:  # noqa: BLE001
            report.check(f'import {module}', False, f'{why}: {str(e)[:150]}')
        else:
            report.check(f'import {module}', True, why)


def _notes(report: Report, root: Path) -> None:
    delegate = root / 'tools' / 'delegate_tool.py'
    try:
        if 'acp_command' in delegate.read_text(encoding='utf-8', errors='ignore'):
            report.notes.append('delegate_task still takes acp_command: subagents stay off')
    except OSError:
        pass
    review = root / 'agent' / 'background_review.py'
    try:
        if 'redirect_stdout' in review.read_text(encoding='utf-8', errors='ignore'):
            report.notes.append('background review still swaps stdout: nudges stay 0')
    except OSError:
        pass


def _version() -> str:
    try:
        from importlib.metadata import version  # noqa: PLC0415

        return version('janus-agent')
    except Exception:  # noqa: BLE001
        return ''


def _commit() -> str:
    """The commit this install came from, from pip's record of the git or archive install."""
    try:
        from importlib.metadata import distribution  # noqa: PLC0415

        origin = json.loads(distribution('janus-agent').read_text('direct_url.json') or '{}')
    except Exception:  # noqa: BLE001
        return ''
    commit = str((origin.get('vcs_info') or {}).get('commit_id') or '')
    if not commit:
        archive = re.search(r'/archive/([0-9a-f]{40})\.tar\.gz$', str(origin.get('url') or ''))
        commit = archive.group(1) if archive else ''
    return commit if re.fullmatch(r'[0-9a-f]{40}', commit) else ''


def run(janus: Path | None = None) -> Report:
    """Check the install this Python belongs to; ``janus`` defaults to its entry point."""
    report = Report()
    root = _source_root()
    if root is None:
        report.check('janus importable', False, 'toolsets module not found')
        return report
    texts = _sources(root)
    _check_toolsets(report)
    for key, pattern in CONFIG_KEYS.items():
        report.check(f'config {key}', _found(texts, pattern))
    for name, pattern in NAMES.items():
        report.check(name, _found(texts, pattern))
    for name, pattern in SOFT_NAMES.items():
        report.check(name, _found(texts, pattern), required=False)
    _check_state(report, texts)
    _check_hooks(report)
    _check_imports(report)
    _check_cli(report, janus or Path(sys.executable).with_name('janus'))
    _notes(report, root)
    return report


def _arg(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1] if flag in argv[:-1] else ''


def main(argv: list[str]) -> int:
    janus = _arg(argv, '--janus')
    report = run(Path(janus) if janus else None)
    print(
        json.dumps(
            {
                'ok': report.ok,
                'version': _version(),
                'commit': _commit(),
                # The ref the build wanted when this install is its fallback, else ''.
                'fallback': _arg(argv, '--fallback-from'),
                'checks': report.checks,
                'notes': report.notes,
            },
            indent=1,
        )
    )
    return 0 if report.ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

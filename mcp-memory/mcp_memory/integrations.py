"""Generate reviewable host configuration without modifying host settings."""
import json
import os
from pathlib import Path
import shlex
import sys

from mcp_memory.hooks import HOSTS

EVENTS = {
    'codex': ('SessionStart', 'UserPromptSubmit', 'PostToolUse', 'Stop'),
    'claude-code': ('SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PostToolUseFailure', 'Stop'),
    'kiro': ('SessionStart', 'PromptSubmit', 'PostToolUse', 'Stop'),
    'qoder': ('SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PostToolUseFailure', 'Stop'),
    'antigravity': ('SessionStart', 'PreInvocation', 'PostToolUse', 'Stop'),
}


def generate(output_dir, source_root=None, python=None, windows=None):
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    root = Path(source_root or Path(__file__).resolve().parent.parent).resolve()
    executable = str(Path(python or sys.executable).resolve())
    windows = os.name == 'nt' if windows is None else windows
    wrapper = output / 'run-hook.cmd'
    if windows:
        # Inherit UTF-8 stdin directly; no PowerShell script-policy changes or data interpolation.
        for path in (executable, str(root), str(output)):
            if any(character in path for character in ('%', '"', '\r', '\n')):
                raise ValueError('Windows launcher paths cannot contain %, quotes or newlines')
        wrapper.write_text('@echo off\nsetlocal DisableDelayedExpansion\n'
            f'"{executable}" "{root / "hook_entry.py"}" --host %1 --event %2\n'
            'exit /b %errorlevel%\n', encoding='utf-8')
    generated = []
    for host in HOSTS:
        def command(event):
            if windows:
                if '"' in str(wrapper):
                    raise ValueError('Configuration output path cannot contain double quotes')
                return f'cmd.exe /d /c call "{wrapper}" {host} {event}'
            return shlex.join([executable, str(root / 'hook_entry.py'), '--host', host, '--event', event])
        if host == 'kiro':
            document = {'version': 'v1', 'hooks': [{'name': 'Private memory ' + event, 'trigger': event,
                'action': {'type': 'command', 'command': command(event)}, 'timeout': 20} for event in EVENTS[host]]}
        elif host == 'antigravity':
            entries = {}
            for event in EVENTS[host]:
                handler = {'type': 'command', 'command': command(event), 'timeout': 20}
                entries[event] = [{'hooks': [handler]}] if event in ('PreToolUse', 'PostToolUse') else [handler]
            document = {'private-mcp-memory': entries}
        else:
            document = {'hooks': {event: [{'hooks': [{'type': 'command', 'command': command(event), 'timeout': 20}]}]
                for event in EVENTS[host]}}
        destination = output / (host + '.hooks.json')
        destination.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        generated.append(str(destination))
    mcp = {'mcpServers': {'mcp-memory': {'command': executable, 'args': [str(root / 'server_entry.py')], 'env': {'PYTHONUNBUFFERED': '1'}}}}
    (output / 'mcp-config.json').write_text(json.dumps(mcp, indent=2) + '\n', encoding='utf-8')
    return {'generated': generated, 'mcp_config': str(output / 'mcp-config.json'), 'installed': False,
            'note': 'Review and merge into host settings. Codex/Claude hooks may require explicit trust.'}

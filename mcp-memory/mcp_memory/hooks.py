"""Host adapters. Local command hooks capture events without model tool selection.

No transcript reading, model sampling, shell execution or network access occurs here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from mcp_memory.config import settings
from mcp_memory.db import MemoryDB, project_identity
from mcp_memory.engine import MemoryEngine, CORRECTION_PATTERN
from mcp_memory.scrubber import scrub_text, scrub_value

HOSTS = ('codex', 'claude-code', 'kiro', 'qoder', 'antigravity')


def _object(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            result = json.loads(value)
            return result if isinstance(result, dict) else {'output': value}
        except ValueError:
            return {'output': value}
    return {}


def _status(value, depth=0):
    if depth > 5:
        return None
    if isinstance(value, str):
        try:
            return _status(json.loads(value), depth + 1)
        except ValueError:
            return None
    if isinstance(value, list):
        found = [_status(item, depth + 1) for item in value]
        return next((item for item in found if item is not None and item != 0), next((item for item in found if item is not None), None))
    if isinstance(value, dict):
        for key in ('exit_code', 'exitCode', 'returncode', 'exit_status'):
            if isinstance(value.get(key), int) and not isinstance(value.get(key), bool):
                return value[key]
        if value.get('isError') is True or value.get('is_error') is True or value.get('success') is False:
            return 1
        for key in ('structuredContent', 'result', 'content', 'text', 'tool_result'):
            if key in value:
                status = _status(value[key], depth + 1)
                if status is not None:
                    return status
        if value.get('isError') is False or value.get('success') is True:
            return 0
    return None


def normalize(host, raw, forced_event=None):
    if host not in HOSTS or not isinstance(raw, dict):
        raise ValueError('Unknown host or non-object hook payload')
    event = forced_event or raw.get('hook_event_name') or raw.get('hookEventName') or raw.get('event') or raw.get('trigger')
    if not isinstance(event, str):
        raise ValueError('Hook event is missing; pass --event for hosts that omit it')
    event = {'promptSubmit': 'UserPromptSubmit', 'PromptSubmit': 'UserPromptSubmit', 'agentStop': 'Stop',
             'AgentStop': 'Stop', 'postToolUse': 'PostToolUse', 'preToolUse': 'PreToolUse',
             'agentSpawn': 'SessionStart', 'AgentSpawn': 'SessionStart'}.get(event, event)
    cwd = raw.get('cwd') or raw.get('workspaceRoot') or (raw.get('workspacePaths') or [None])[0]
    session = raw.get('session_id') or raw.get('sessionId') or raw.get('conversationId')
    if not isinstance(cwd, str) or not isinstance(session, str) or not session:
        raise ValueError('Hook payload must contain a working directory and session ID')
    call = _object(raw.get('toolCall'))
    tool = str(raw.get('tool_name') or call.get('name') or '')
    args = _object(raw.get('tool_input') or call.get('args') or {})
    response = raw.get('tool_response', raw.get('tool_result', raw.get('toolResult', raw.get('result', {}))))
    command = args.get('command') or args.get('cmd') or args.get('CommandLine') or args.get('command_line') or args.get('sql') or args.get('query') or ''
    command = command if isinstance(command, str) else json.dumps(command, sort_keys=True)
    canonical_tool = tool.lower().replace('-', '_')
    if 'mcp_memory' in canonical_tool or 'memory_ingest' in canonical_tool or re.search(r'\bmcp_memory\.(hooks|cli)\b|\bhook_entry\.py\b', command):
        return {'ignored': True}
    return {'host': host, 'event': event, 'session_id': session, 'project_name': project_identity(cwd),
        'tool_name': tool, 'args': args, 'response': response, 'error': raw.get('error'),
        'command': command, 'event_id': raw.get('tool_use_id') or raw.get('tool_call_id') or raw.get('request_set_id'),
        'signature': hashlib.sha256(json.dumps([tool, command, args.get('cwd') or args.get('Cwd') or cwd], sort_keys=True).encode()).hexdigest() if command else '',
        'prompt': raw.get('prompt') or (os.environ.get('USER_PROMPT', '') if host == 'kiro' else ''),
        'summary': raw.get('last_assistant_message') or raw.get('summary') or ''}


def handle(host, raw, engine, forced_event=None):
    event = normalize(host, raw, forced_event)
    if event.get('ignored'):
        return ''
    kind = event['event']
    scope = event['project_name']
    shared = dict(host=host, session_id=event['session_id'], project_name=scope,
                  tool_name=event['tool_name'], event_id=event['event_id'], signature=event['signature'])
    if kind in ('SessionStart', 'UserPromptSubmit', 'PreInvocation'):
        prompt = str(event['prompt'])[:4000]
        if kind == 'UserPromptSubmit' and CORRECTION_PATTERN.search(prompt):
            engine.observe(kind='user_correction', payload={'prompt': prompt}, **shared)
        return engine.briefing(scope, query=prompt)
    if kind in ('PostToolUse', 'PostToolUseFailure'):
        result = scrub_value(_object(event['response']))
        exit_code = _status(event['response'])
        failed = kind == 'PostToolUseFailure' or bool(event['error']) or (exit_code is not None and exit_code != 0)
        payload = {'command': scrub_text(event['command']), 'error': scrub_text(str(event['error'] or result.get('error') or ''))[:2000],
                   'output': str(result.get('output') or result.get('stderr') or result.get('stdout') or '')[:3000]}
        if failed:
            engine.observe(kind='tool_failure', payload=payload, **shared)
        elif exit_code == 0 or (host == 'antigravity' and 'error' in raw and not raw['error']):
            # Empty Antigravity error means host-reported completion; not causal validation.
            engine.observe(kind='tool_success', payload={'command': event['command']}, **shared)
        if not failed and re.search(r'edit|write|patch|replace|create_file', event['tool_name'], re.I):
            paths = event['args'].get('file_path') or event['args'].get('path') or event['args'].get('TargetFile')
            if paths:
                engine.observe(kind='tool_edit', payload={'path': str(paths)[:1500]}, **shared)
        return ''
    if kind == 'Stop' and event['summary']:
        engine.observe(kind='task_summary', payload={'summary': str(event['summary'])[:8000]}, **shared)
    return ''


def format_context(host, event_name, context):
    if host == 'kiro':
        return context
    if not context:
        return json.dumps({'decision': 'stop'}) if host == 'antigravity' and event_name == 'Stop' else '{}'
    if host == 'antigravity':
        return json.dumps({'injectSteps': [{'ephemeralMessage': context}]})
    return json.dumps({'hookSpecificOutput': {'hookEventName': event_name, 'additionalContext': context}})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', choices=HOSTS, required=True)
    parser.add_argument('--event', help='Explicit event name, required for Antigravity payloads')
    args = parser.parse_args(argv)
    try:
        raw_bytes = sys.stdin.buffer.read(settings.max_event_bytes + 1)
        if len(raw_bytes) > settings.max_event_bytes:
            raise ValueError('Hook input exceeds configured byte limit')
        raw = json.loads(raw_bytes.decode('utf-8-sig'))
        if not isinstance(raw, dict):
            raise ValueError('Hook payload must be a JSON object')
        try:
            from mcp_memory.ipc import dispatch_hook_via_ipc
            ipc_output = dispatch_hook_via_ipc(args.host, args.event, raw)
            if ipc_output is not None:
                print(ipc_output)
                return 0
        except Exception:
            pass
        engine = MemoryEngine()
        context = handle(args.host, raw, engine, args.event)
        event = normalize(args.host, raw, args.event)
        print(format_context(args.host, event.get('event', args.event), context))
    except Exception as error:
        # Fail open for agent execution, but expose an actionable, sanitized diagnostic.
        print('mcp-memory hook skipped: ' + scrub_text(str(error))[:500], file=sys.stderr)
        print('' if args.host == 'kiro' else '{}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

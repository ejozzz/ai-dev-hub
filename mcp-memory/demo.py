"""Isolated autolearning demonstration. Never writes to personal memory."""
import tempfile
from pathlib import Path
from mcp_memory.db import MemoryDB, project_identity
from mcp_memory.engine import MemoryEngine
from mcp_memory.hooks import handle


def main():
    with tempfile.TemporaryDirectory() as directory:
        db = MemoryDB(str(Path(directory) / 'demo.db'))
        learner = MemoryEngine(db)
        raw = {'hook_event_name': 'PostToolUse', 'cwd': directory, 'session_id': 'demo',
               'tool_name': 'Bash', 'tool_input': {'command': 'python -m pytest'},
               'tool_response': {'exit_code': 1, 'output': 'A focused test failed'}}
        handle('codex', raw, learner)
        raw['tool_response'] = {'exit_code': 0, 'output': 'Tests passed after an intervention'}
        handle('codex', raw, learner)
        print(learner.briefing(project_identity(directory), query='pytest'))
        print('\nDemo database discarded; personal memory unchanged.')


if __name__ == '__main__':
    main()

@echo off
setlocal DisableDelayedExpansion
"C:\path\to\ai-mcp-assistant\code-context\.venv\Scripts\python.exe" "C:\path\to\ai-mcp-assistant\mcp-memory\hook_entry.py" --host %1 --event %2
exit /b %errorlevel%

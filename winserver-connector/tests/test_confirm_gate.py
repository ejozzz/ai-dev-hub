"""Verify the confirm gate on every mutating tool and its absence on read-only tools.

These tests run WITHOUT a live Windows server: a mutating tool called without `confirm`
must return a requires_confirmation payload BEFORE attempting any connection, so no
network access occurs. We additionally patch the WinRM manager to blow up if it is ever
invoked, proving the gate returns early.
"""

import inspect

import pytest

import winserver_connector.server as srv


MUTATING_TOOLS = [
    "win_run_powershell",
    "win_restart_service",
    "win_set_service",
    "win_recycle_app_pool",
    "win_set_app_pool",
    "win_restart_iis_site",
]

READONLY_TOOLS = [
    "win_save_connection",
    "win_list_connections",
    "win_set_active_connection",
    "win_remove_connection",
    "win_test_connection",
    "win_system_info",
    "win_iis_sites",
    "win_iis_site_status",
    "win_event_log",
    "win_service_status",
    "win_read_log",
]


# A representative set of calls that omit `confirm` for each mutating tool.
MUTATING_CALLS = {
    "win_run_powershell": lambda: srv.win_run_powershell("Remove-Item C:\\x"),
    "win_restart_service": lambda: srv.win_restart_service("W3SVC"),
    "win_set_service": lambda: srv.win_set_service("W3SVC", action="stop"),
    "win_recycle_app_pool": lambda: srv.win_recycle_app_pool("DefaultAppPool"),
    "win_set_app_pool": lambda: srv.win_set_app_pool("DefaultAppPool", action="stop"),
    "win_restart_iis_site": lambda: srv.win_restart_iis_site("Default Web Site", action="stop"),
}


@pytest.fixture(autouse=True)
def forbid_connections(monkeypatch):
    """Make any attempt to connect raise, so the gate's early-return is enforced."""
    def boom(*args, **kwargs):
        raise AssertionError("A mutating tool attempted to connect/execute without confirm=True")

    monkeypatch.setattr(srv.winrm_mgr, "run_ps", boom)
    monkeypatch.setattr(srv.winrm_mgr, "test_connection", boom)
    monkeypatch.setattr(srv.store, "get_host", boom)


@pytest.mark.parametrize("tool_name", MUTATING_TOOLS)
def test_mutating_tool_requires_confirmation(tool_name):
    result = MUTATING_CALLS[tool_name]()
    assert isinstance(result, dict)
    assert result.get("requires_confirmation") is True
    assert result.get("success") is False
    assert "warning" in result and result["warning"]


@pytest.mark.parametrize("tool_name", MUTATING_TOOLS)
def test_mutating_tool_has_confirm_param(tool_name):
    sig = inspect.signature(getattr(srv, tool_name))
    assert "confirm" in sig.parameters, f"{tool_name} must take a confirm parameter"
    assert sig.parameters["confirm"].default is False, f"{tool_name} confirm must default to False"


@pytest.mark.parametrize("tool_name", READONLY_TOOLS)
def test_readonly_tool_has_no_confirm_param(tool_name):
    sig = inspect.signature(getattr(srv, tool_name))
    assert "confirm" not in sig.parameters, f"read-only tool {tool_name} must not take confirm"

"""Verify the package imports cleanly regardless of the current working directory.

This reproduces the sibling project's "importable from any cwd" check: a packaging
misconfiguration can make the modules import only when cwd is the project root.
"""

import importlib
import os

import pytest


MODULES = [
    "winserver_connector",
    "winserver_connector.server",
    "winserver_connector.credential_store",
    "winserver_connector.winrm_client",
    "winserver_connector.models",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_import_from_temp_cwd(module_name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert os.getcwd() == str(tmp_path)
    mod = importlib.import_module(module_name)
    assert mod is not None
    importlib.reload(mod)

from unittest.mock import MagicMock, patch
import pytest

from rhel_mcp.ssh_client import SSHManager, _load_pkey_from_str
from rhel_mcp.models import HostProfile


def test_ssh_manager_test_connection_failure():
    manager = SSHManager()
    profile = HostProfile(
        alias="bad-host",
        host="192.0.2.1",  # Test-net unreachable IP
        username="test",
        password="bad",
        port=22,
    )
    # Test with very short timeout to avoid waiting long
    res = manager.test_connection(profile, timeout=1)
    assert res.success is False
    assert res.error is not None
    assert res.alias == "bad-host"


def test_ssh_manager_run_command_mock():
    manager = SSHManager()
    profile = HostProfile(
        alias="mock-rhel",
        host="127.0.0.1",
        username="rheluser",
        password="dummy",
    )

    mock_client = MagicMock()
    mock_channel = MagicMock()
    mock_channel.recv_exit_status.return_value = 0
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b"Red Hat Enterprise Linux release 9.4 (Plow)\n"
    mock_stdout.channel = mock_channel
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b""

    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)

    with patch.object(manager, "connect", return_value=mock_client):
        res = manager.run_command(profile, "cat /etc/redhat-release")
        assert res.exit_code == 0
        assert "Red Hat Enterprise Linux" in res.stdout
        assert res.alias == "mock-rhel"


def test_load_pkey_invalid_string():
    with pytest.raises(ValueError) as excinfo:
        _load_pkey_from_str("NOT_A_VALID_KEY")
    assert "Could not parse private key" in str(excinfo.value)

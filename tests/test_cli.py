import sys

import pytest

from src.cli.main import cli


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["ao", *args])
    cli()


def test_logs_tail_default(monkeypatch, capsys):
    run_cli(monkeypatch, "logs", "agent-123")

    assert "Fetching last 50 log lines for agent: agent-123" in capsys.readouterr().out


def test_logs_tail_accepts_configured_value(monkeypatch, capsys):
    run_cli(monkeypatch, "logs", "agent-123", "--tail", "250")

    assert "Fetching last 250 log lines for agent: agent-123" in capsys.readouterr().out


def test_logs_tail_rejects_oversized_value(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc_info:
        run_cli(monkeypatch, "logs", "agent-123", "--tail", "1001")

    assert exc_info.value.code == 2
    assert "tail must be at most 1000" in capsys.readouterr().err


def test_logs_tail_rejects_non_positive_value(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc_info:
        run_cli(monkeypatch, "logs", "agent-123", "--tail", "0")

    assert exc_info.value.code == 2
    assert "tail must be at least 1" in capsys.readouterr().err

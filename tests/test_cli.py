import sys

import pytest

from src.cli.main import cli


def test_cli_writes_command_data_to_stdout(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ao", "status"])

    cli()

    captured = capsys.readouterr()
    assert captured.out == "Checking agent status...\n"
    assert captured.err == ""


def test_cli_writes_missing_command_error_to_stderr(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ao"])

    with pytest.raises(SystemExit) as exc_info:
        cli()

    captured = capsys.readouterr()
    assert exc_info.value.code == 1
    assert captured.out == ""
    assert "error: command is required" in captured.err
    assert "Available commands" in captured.err

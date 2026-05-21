import sys

import pytest

import src.cli.main as cli_module
from src.cli.main import cli


def test_cli_deploy_success_exits_zero_without_system_exit(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ao", "deploy", "agent.json"])

    cli()

    captured = capsys.readouterr()
    assert captured.out == "Deploying agent from manifest: agent.json\n"
    assert captured.err == ""


def test_cli_deploy_failure_exits_nonzero(monkeypatch, capsys):
    def fail_deploy(manifest):
        raise RuntimeError("orchestrator unavailable")

    monkeypatch.setattr(sys, "argv", ["ao", "deploy", "agent.json"])
    monkeypatch.setattr(cli_module, "_deploy_agent", fail_deploy)

    with pytest.raises(SystemExit) as exc_info:
        cli()

    captured = capsys.readouterr()
    assert exc_info.value.code == 1
    assert captured.out == ""
    assert captured.err == "Deploy failed: orchestrator unavailable\n"

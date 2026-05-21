from unittest.mock import Mock

import pytest

import src.agent.runtime as runtime_module
from src.agent.runtime import AgentRuntime, RuntimeState


def test_start_rejects_reserved_child_env_before_launch(monkeypatch):
    popen = Mock()
    monkeypatch.setattr(runtime_module.subprocess, "Popen", popen)
    runtime = AgentRuntime()

    with pytest.raises(
        ValueError,
        match="Reserved child environment keys cannot be overridden: AO_AGENT_ID",
    ):
        runtime.start("agent-1", ["python", "-c", "pass"], env={"AO_AGENT_ID": "other"})

    popen.assert_not_called()
    assert runtime.get_state("agent-1") is RuntimeState.STOPPED


def test_start_sets_reserved_child_env_after_user_env(monkeypatch):
    proc = Mock()
    proc.pid = 123
    proc.poll.return_value = None
    popen = Mock(return_value=proc)
    monkeypatch.setattr(runtime_module.subprocess, "Popen", popen)
    runtime = AgentRuntime()

    assert runtime.start("agent-1", ["python", "-c", "pass"], env={"CUSTOM": "value"})

    process_env = popen.call_args.kwargs["env"]
    assert process_env["CUSTOM"] == "value"
    assert process_env["AO_AGENT_ID"] == "agent-1"
    assert runtime.get_state("agent-1") is RuntimeState.RUNNING

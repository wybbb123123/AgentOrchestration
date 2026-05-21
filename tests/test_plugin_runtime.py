from src.orchestrator.plugin_runtime import PluginRuntime


class TestPluginRuntime:
    def test_invalid_manifest_rejects_before_loading_hooks(self):
        runtime = PluginRuntime()
        loader_calls = []
        manifest = {"name": "bad-plugin", "hooks": [{"event": "task.started"}]}

        outcome = runtime.load_manifest("run-1", manifest, lambda value: loader_calls.append(value))

        assert outcome.status == "rejected"
        assert outcome.attempts == 1
        assert "handler" in outcome.reason
        assert loader_calls == []
        assert runtime.hooks_for("run-1") == []
        assert not runtime.is_locked("run-1")

    def test_valid_manifest_loads_hooks_once_for_terminal_outcome(self):
        runtime = PluginRuntime()
        manifest = {
            "name": "audit-plugin",
            "hooks": [{"event": "task.started", "handler": "audit.on_start"}],
        }
        loader_calls = []

        def load_hooks(value):
            loader_calls.append(value)
            return value["hooks"]

        first = runtime.load_manifest("run-1", manifest, load_hooks)
        second = runtime.load_manifest("run-1", manifest, load_hooks)

        assert first.status == "loaded"
        assert second == first
        assert loader_calls == [manifest]
        assert runtime.hooks_for("run-1") == manifest["hooks"]

    def test_loader_failure_has_bounded_retry_and_no_stale_lock(self):
        runtime = PluginRuntime(max_retries=2)
        manifest = {
            "name": "audit-plugin",
            "hooks": [{"event": "task.started", "handler": "audit.on_start"}],
        }
        attempts = []

        def fail_loader(value):
            attempts.append(value)
            raise RuntimeError("hook import failed")

        first = runtime.load_manifest("run-1", manifest, fail_loader)
        second = runtime.load_manifest("run-1", manifest, fail_loader)
        third = runtime.load_manifest("run-1", manifest, fail_loader)

        assert first.status == "retryable"
        assert second.status == "failed"
        assert third == second
        assert len(attempts) == 2
        assert runtime.hooks_for("run-1") == []
        assert not runtime.is_locked("run-1")

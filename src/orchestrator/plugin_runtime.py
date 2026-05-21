"""Plugin runtime helpers with manifest validation."""

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from src.common.errors import ConfigurationError


TERMINAL_OUTCOMES = {"loaded", "rejected", "failed"}


@dataclass(frozen=True)
class PluginOutcome:
    status: str
    attempts: int
    reason: Optional[str] = None


class PluginRuntime:
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self._hooks: Dict[str, List[Dict[str, Any]]] = {}
        self._outcomes: Dict[str, PluginOutcome] = {}
        self._locks = set()

    def load_manifest(
        self,
        run_id: str,
        manifest: Dict[str, Any],
        hook_loader: Callable[[Dict[str, Any]], List[Dict[str, Any]]],
    ) -> PluginOutcome:
        existing = self._outcomes.get(run_id)
        if existing and existing.status in TERMINAL_OUTCOMES:
            return existing

        self._locks.add(run_id)
        attempts = (existing.attempts if existing else 0) + 1
        try:
            self._validate_manifest(manifest)
            loaded_hooks = hook_loader(manifest)
            self._hooks[run_id] = loaded_hooks
            outcome = PluginOutcome("loaded", attempts)
            self._outcomes[run_id] = outcome
            return outcome
        except ConfigurationError as exc:
            outcome = PluginOutcome("rejected", attempts, str(exc))
            self._outcomes[run_id] = outcome
            return outcome
        except Exception as exc:
            status = "failed" if attempts >= self.max_retries else "retryable"
            outcome = PluginOutcome(status, attempts, str(exc))
            self._outcomes[run_id] = outcome
            return outcome
        finally:
            self._locks.discard(run_id)

    def hooks_for(self, run_id: str) -> List[Dict[str, Any]]:
        return list(self._hooks.get(run_id, []))

    def outcome_for(self, run_id: str) -> Optional[PluginOutcome]:
        return self._outcomes.get(run_id)

    def is_locked(self, run_id: str) -> bool:
        return run_id in self._locks

    @staticmethod
    def _validate_manifest(manifest: Dict[str, Any]) -> None:
        if not isinstance(manifest, dict):
            raise ConfigurationError("plugin manifest must be an object")
        if not isinstance(manifest.get("name"), str) or not manifest["name"].strip():
            raise ConfigurationError("plugin manifest requires a non-empty name")

        hooks = manifest.get("hooks", [])
        if not isinstance(hooks, list):
            raise ConfigurationError("plugin manifest hooks must be a list")
        for index, hook in enumerate(hooks):
            if not isinstance(hook, dict):
                raise ConfigurationError(f"plugin hook {index} must be an object")
            if not isinstance(hook.get("event"), str) or not hook["event"].strip():
                raise ConfigurationError(f"plugin hook {index} requires a non-empty event")
            if not isinstance(hook.get("handler"), str) or not hook["handler"].strip():
                raise ConfigurationError(f"plugin hook {index} requires a non-empty handler")

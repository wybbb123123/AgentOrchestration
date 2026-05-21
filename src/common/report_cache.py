"""Authorization-aware cache for report results."""

import json
from dataclasses import dataclass
from typing import Any, Callable, Dict, Hashable, Optional, Tuple

from .errors import AuthenticationError


@dataclass(frozen=True)
class ReportAuthContext:
    user_id: str
    workspace_id: str
    role: str
    auth_version: Hashable = 0


AccessValidator = Callable[[ReportAuthContext, Dict[str, Any]], bool]


class ReportCache:
    def __init__(self, access_validator: Optional[AccessValidator] = None):
        self._cache: Dict[Tuple[str, str, str, str, Hashable], Any] = {}
        self._access_validator = access_validator or self._allow_access

    def get(self, query: Dict[str, Any], auth_context: ReportAuthContext) -> Optional[Any]:
        self._ensure_access(query, auth_context)
        return self._cache.get(self._cache_key(query, auth_context))

    def set(self, query: Dict[str, Any], auth_context: ReportAuthContext, result: Any) -> None:
        self._ensure_access(query, auth_context)
        self._cache[self._cache_key(query, auth_context)] = result

    def get_or_set(
        self,
        query: Dict[str, Any],
        auth_context: ReportAuthContext,
        loader: Callable[[], Any],
    ) -> Any:
        cached = self.get(query, auth_context)
        if cached is not None:
            return cached
        result = loader()
        self.set(query, auth_context, result)
        return result

    def _ensure_access(self, query: Dict[str, Any], auth_context: ReportAuthContext) -> None:
        if not self._access_validator(auth_context, query):
            raise AuthenticationError("report access denied")

    def _cache_key(self, query: Dict[str, Any], auth_context: ReportAuthContext) -> Tuple[str, str, str, str, Hashable]:
        return (
            self._query_fingerprint(query),
            auth_context.user_id,
            auth_context.workspace_id,
            auth_context.role,
            auth_context.auth_version,
        )

    @staticmethod
    def _query_fingerprint(query: Dict[str, Any]) -> str:
        return json.dumps(query, sort_keys=True, separators=(",", ":"), default=str)

    @staticmethod
    def _allow_access(auth_context: ReportAuthContext, query: Dict[str, Any]) -> bool:
        return True

import pytest

from src.common.errors import AuthenticationError
from src.common.report_cache import ReportAuthContext, ReportCache


class TestReportCache:
    def test_role_downgrade_does_not_reuse_admin_report(self):
        query = {"report": "usage", "range": "30d"}
        cache = ReportCache()
        admin = ReportAuthContext(
            user_id="user-1",
            workspace_id="workspace-1",
            role="admin",
            auth_version=1,
        )
        viewer = ReportAuthContext(
            user_id="user-1",
            workspace_id="workspace-1",
            role="viewer",
            auth_version=2,
        )

        cache.set(query, admin, {"rows": ["admin-only"]})

        assert cache.get(query, viewer) is None

    def test_workspace_removal_blocks_cached_report(self):
        query = {"report": "usage"}
        active_workspaces = {"workspace-1"}

        def can_access(auth_context, query):
            return auth_context.workspace_id in active_workspaces

        cache = ReportCache(access_validator=can_access)
        auth_context = ReportAuthContext(
            user_id="user-1",
            workspace_id="workspace-1",
            role="admin",
            auth_version=1,
        )
        cache.set(query, auth_context, {"rows": ["workspace-data"]})

        active_workspaces.clear()

        with pytest.raises(AuthenticationError, match="report access denied"):
            cache.get(query, auth_context)

    def test_query_fingerprint_is_stable_for_parameter_order(self):
        auth_context = ReportAuthContext(
            user_id="user-1",
            workspace_id="workspace-1",
            role="admin",
            auth_version=1,
        )
        cache = ReportCache()

        cache.set({"range": "7d", "report": "usage"}, auth_context, {"rows": [1]})

        assert cache.get({"report": "usage", "range": "7d"}, auth_context) == {"rows": [1]}

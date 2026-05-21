from datetime import datetime, timedelta, timezone

import pytest

from src.deploy.migration_preflight import (
    BackupVerification,
    MigrationMetadata,
    MigrationPreflightError,
    assert_migration_preflight,
    check_migration_preflight,
)


NOW = datetime(2026, 5, 21, 10, 15, tzinfo=timezone.utc)


def test_migration_metadata_must_declare_destructive():
    with pytest.raises(ValueError, match="destructive"):
        MigrationMetadata.from_dict({"name": "add-index"})


def test_non_destructive_migration_does_not_require_backup():
    report = check_migration_preflight(
        MigrationMetadata("add-search-index", destructive=False),
        now=NOW,
    )

    assert report.allowed is True
    assert report.destructive is False
    assert report.restore_check_status == "not_required"
    assert report.backup_timestamp is None


def test_destructive_migration_fails_without_backup():
    report = check_migration_preflight(
        MigrationMetadata("drop-legacy-events", destructive=True),
        now=NOW,
    )

    assert report.allowed is False
    assert report.restore_check_status == "missing"
    assert report.backup_timestamp is None


def test_destructive_migration_fails_when_restore_not_verified():
    backup = BackupVerification(
        backup_id="snapshot-001",
        created_at=NOW - timedelta(minutes=15),
        restore_verified=False,
    )

    report = check_migration_preflight(
        MigrationMetadata("rewrite-user-table", destructive=True),
        backup,
        now=NOW,
    )

    assert report.allowed is False
    assert report.restore_check_status == "failed"
    assert report.backup_id == "snapshot-001"
    assert report.backup_timestamp == backup.created_at


def test_backup_restore_verified_must_be_boolean():
    with pytest.raises(TypeError, match="restore_verified"):
        BackupVerification.from_dict(
            {
                "backup_id": "snapshot-bad",
                "created_at": NOW.isoformat(),
                "restore_verified": "false",
            }
        )


def test_destructive_migration_fails_with_stale_verified_backup():
    backup = BackupVerification(
        backup_id="snapshot-002",
        created_at=NOW - timedelta(hours=25),
        restore_verified=True,
    )

    report = check_migration_preflight(
        MigrationMetadata("delete-legacy-rows", destructive=True),
        backup,
        now=NOW,
    )

    assert report.allowed is False
    assert report.restore_check_status == "stale"
    assert report.backup_timestamp == backup.created_at


def test_destructive_migration_passes_with_recent_verified_backup():
    backup = BackupVerification(
        backup_id="snapshot-003",
        created_at=NOW - timedelta(hours=2),
        restore_verified=True,
        restore_checked_at=NOW - timedelta(minutes=10),
    )

    report = assert_migration_preflight(
        {"name": "drop-obsolete-table", "destructive": True},
        {
            "backup_id": backup.backup_id,
            "created_at": backup.created_at.isoformat(),
            "restore_verified": True,
            "restore_checked_at": backup.restore_checked_at.isoformat(),
        },
        now=NOW,
    )

    assert report.allowed is True
    assert report.restore_check_status == "verified"
    assert report.backup_timestamp == backup.created_at
    assert report.to_dict()["backup_timestamp"] == backup.created_at.isoformat()


def test_assert_preflight_raises_with_report_for_blocked_migration():
    with pytest.raises(MigrationPreflightError) as error:
        assert_migration_preflight(
            MigrationMetadata("drop-audit-log", destructive=True),
            now=NOW,
        )

    assert error.value.report.allowed is False
    assert error.value.report.restore_check_status == "missing"

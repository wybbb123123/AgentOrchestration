"""Preflight checks for database migrations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional


DEFAULT_BACKUP_MAX_AGE = timedelta(hours=24)


class MigrationPreflightError(RuntimeError):
    """Raised when a migration is blocked by deployment preflight."""

    def __init__(self, report: "MigrationPreflightReport"):
        super().__init__(report.reason)
        self.report = report


@dataclass(frozen=True)
class MigrationMetadata:
    """Metadata supplied by a migration before deployment."""

    name: str
    destructive: bool
    description: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MigrationMetadata":
        if "name" not in data:
            raise ValueError("Migration metadata must include name")
        if "destructive" not in data:
            raise ValueError("Migration metadata must declare destructive")
        destructive = data["destructive"]
        if not isinstance(destructive, bool):
            raise TypeError("Migration metadata destructive must be a bool")
        return cls(
            name=str(data["name"]),
            destructive=destructive,
            description=str(data.get("description", "")),
        )


@dataclass(frozen=True)
class BackupVerification:
    """Backup freshness and restore-verification evidence."""

    backup_id: str
    created_at: datetime
    restore_verified: bool
    restore_checked_at: Optional[datetime] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BackupVerification":
        restore_verified = data.get("restore_verified", False)
        if not isinstance(restore_verified, bool):
            raise TypeError("Backup restore_verified must be a bool")
        return cls(
            backup_id=str(data.get("backup_id", "")),
            created_at=_coerce_datetime(data.get("created_at"), "created_at"),
            restore_verified=restore_verified,
            restore_checked_at=_coerce_datetime(
                data.get("restore_checked_at"),
                "restore_checked_at",
                required=False,
            ),
        )


@dataclass(frozen=True)
class MigrationPreflightReport:
    migration_name: str
    destructive: bool
    allowed: bool
    restore_check_status: str
    reason: str
    backup_timestamp: Optional[datetime] = None
    backup_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "migration_name": self.migration_name,
            "destructive": self.destructive,
            "allowed": self.allowed,
            "restore_check_status": self.restore_check_status,
            "reason": self.reason,
            "backup_timestamp": self.backup_timestamp.isoformat()
            if self.backup_timestamp
            else None,
            "backup_id": self.backup_id,
        }


def check_migration_preflight(
    migration: MigrationMetadata | Dict[str, Any],
    backup: BackupVerification | Dict[str, Any] | None = None,
    *,
    now: Optional[datetime] = None,
    max_backup_age: timedelta = DEFAULT_BACKUP_MAX_AGE,
) -> MigrationPreflightReport:
    metadata = _coerce_metadata(migration)
    current_time = _coerce_datetime(now or datetime.now(timezone.utc), "now")
    backup_status = _coerce_backup(backup)

    if not metadata.destructive:
        return MigrationPreflightReport(
            migration_name=metadata.name,
            destructive=False,
            allowed=True,
            restore_check_status="not_required",
            reason="Migration is not destructive.",
        )

    if backup_status is None:
        return _blocked(metadata, "missing", "No verified backup was provided.")

    if not backup_status.restore_verified:
        return _blocked(
            metadata,
            "failed",
            "Backup restore verification has not passed.",
            backup_status,
        )

    if current_time - backup_status.created_at > max_backup_age:
        return _blocked(
            metadata,
            "stale",
            "Verified backup is older than the allowed freshness window.",
            backup_status,
        )

    return MigrationPreflightReport(
        migration_name=metadata.name,
        destructive=True,
        allowed=True,
        restore_check_status="verified",
        reason="Destructive migration has a recent verified backup.",
        backup_timestamp=backup_status.created_at,
        backup_id=backup_status.backup_id,
    )


def assert_migration_preflight(
    migration: MigrationMetadata | Dict[str, Any],
    backup: BackupVerification | Dict[str, Any] | None = None,
    *,
    now: Optional[datetime] = None,
    max_backup_age: timedelta = DEFAULT_BACKUP_MAX_AGE,
) -> MigrationPreflightReport:
    report = check_migration_preflight(
        migration,
        backup,
        now=now,
        max_backup_age=max_backup_age,
    )
    if not report.allowed:
        raise MigrationPreflightError(report)
    return report


def _blocked(
    metadata: MigrationMetadata,
    status: str,
    reason: str,
    backup: Optional[BackupVerification] = None,
) -> MigrationPreflightReport:
    return MigrationPreflightReport(
        migration_name=metadata.name,
        destructive=True,
        allowed=False,
        restore_check_status=status,
        reason=reason,
        backup_timestamp=backup.created_at if backup else None,
        backup_id=backup.backup_id if backup else None,
    )


def _coerce_metadata(value: MigrationMetadata | Dict[str, Any]) -> MigrationMetadata:
    if isinstance(value, MigrationMetadata):
        return value
    if isinstance(value, dict):
        return MigrationMetadata.from_dict(value)
    raise TypeError("migration must be MigrationMetadata or dict")


def _coerce_backup(
    value: BackupVerification | Dict[str, Any] | None,
) -> Optional[BackupVerification]:
    if value is None or isinstance(value, BackupVerification):
        return value
    if isinstance(value, dict):
        return BackupVerification.from_dict(value)
    raise TypeError("backup must be BackupVerification, dict, or None")


def _coerce_datetime(
    value: Any,
    field: str,
    *,
    required: bool = True,
) -> Optional[datetime]:
    if value is None:
        if required:
            raise ValueError(f"{field} is required")
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise TypeError(f"{field} must be a datetime or ISO-8601 string")
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value

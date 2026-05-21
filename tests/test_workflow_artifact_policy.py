import pytest

from src.orchestrator.workflow import (
    ArtifactRetentionPolicy,
    StepStatus,
    Workflow,
    WorkflowManager,
    WorkflowPolicyError,
    WorkflowStep,
)


def _handler():
    return "ok"


def test_workflow_rejects_cleanup_step_without_retention_days():
    workflow = Workflow("artifact-cleanup")
    step = WorkflowStep(
        "archive-task-output",
        _handler,
        artifact_policy={"retention_days": 0, "cleanup_schedule": "rate:daily"},
    )

    with pytest.raises(WorkflowPolicyError, match="retention_days"):
        workflow.add_step(step)

    assert workflow.steps == []
    assert workflow.audit_records[-1].event == "registration"
    assert workflow.audit_records[-1].decision == "rejected"


def test_workflow_rejects_required_artifacts_without_cleanup_schedule():
    workflow = Workflow("artifact-cleanup")
    step = WorkflowStep(
        "archive-task-output",
        _handler,
        artifact_policy=ArtifactRetentionPolicy(retention_days=7, cleanup_schedule=""),
    )

    with pytest.raises(WorkflowPolicyError, match="cleanup_schedule"):
        workflow.add_step(step)

    assert workflow.steps == []
    assert workflow.audit_records[-1].step_id == step.id


def test_workflow_rejects_unsupported_cleanup_schedule():
    workflow = Workflow("artifact-cleanup")
    step = WorkflowStep(
        "archive-task-output",
        _handler,
        artifact_policy={"retention_days": 7, "cleanup_schedule": "daily"},
    )

    with pytest.raises(WorkflowPolicyError, match="rate: or cron:"):
        workflow.add_step(step)


def test_valid_artifact_policy_allows_registration_and_execution():
    manager = WorkflowManager()
    workflow = manager.create_workflow("artifact-cleanup")
    workflow.add_step(
        WorkflowStep(
            "archive-task-output",
            _handler,
            artifact_policy={"retention_days": 7, "cleanup_schedule": "rate:daily"},
        )
    )

    assert manager.execute_workflow(workflow.id)
    assert workflow.status == StepStatus.COMPLETED
    assert workflow.audit_records == []


def test_pre_dispatch_revalidates_policy_before_execution():
    manager = WorkflowManager()
    workflow = manager.create_workflow("artifact-cleanup")
    step = WorkflowStep(
        "archive-task-output",
        _handler,
        artifact_policy={"retention_days": 7, "cleanup_schedule": "rate:daily"},
    )
    workflow.add_step(step)

    step.artifact_policy.cleanup_schedule = "manual"

    assert manager.execute_workflow(workflow.id) is False
    assert workflow.status == StepStatus.FAILED
    assert step.status == StepStatus.PENDING
    assert workflow.audit_records[-1].event == "pre_dispatch"
    assert workflow.audit_records[-1].decision == "rejected"

import pytest

from src.sdk.decorators import task


@pytest.mark.parametrize("timeout", [0, -1, -0.5, "30", None, True, False])
def test_task_rejects_invalid_timeout_values(timeout):
    with pytest.raises(ValueError, match="timeout must be a positive number"):
        task(timeout=timeout)


def test_task_accepts_positive_timeout_values():
    @task(timeout=0.5)
    async def handler():
        return "ok"

    assert handler.__task_config__["timeout"] == 0.5

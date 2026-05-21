import pytest

from src.sdk.decorators import on_event


@pytest.mark.parametrize("event_type", ["", "   ", "\t\n"])
def test_on_event_rejects_blank_event_type(event_type):
    with pytest.raises(ValueError, match="event_type must be a non-empty string"):
        on_event(event_type)


def test_on_event_rejects_non_string_event_type():
    with pytest.raises(ValueError, match="event_type must be a non-empty string"):
        on_event(None)


def test_on_event_marks_handler_with_valid_event_type():
    @on_event("agent.started")
    async def handler():
        return "ok"

    assert handler.__event_handler__ == "agent.started"

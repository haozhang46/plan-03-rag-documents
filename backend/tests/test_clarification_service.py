import pytest

from app.agent.clarification import ClarificationService
from app.agent.models.clarification import ClarificationOption


def test_create_and_get_pending():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes"), ClarificationOption(id="no", label="No")]
    rec = svc.create_pending(
        "default:t1", "call_1", "Need search?", opts, allow_multiple=False, allow_free_text=True
    )
    assert rec.status == "pending"
    assert svc.get_pending("default:t1").clarification_id == "call_1"


def test_second_pending_rejected():
    svc = ClarificationService()
    opts = [ClarificationOption(id="a", label="A")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    with pytest.raises(ValueError, match="already pending"):
        svc.create_pending("default:t1", "c2", "Q2?", opts, False, True)


def test_validate_answer_does_not_mutate():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes"), ClarificationOption(id="no", label="No")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    payload = svc.validate_answer("default:t1", "c1", ["yes"], "today only")
    assert payload["selected_option_ids"] == ["yes"]
    assert payload["free_text"] == "today only"
    assert svc.get("default:t1", "c1").status == "pending"
    assert svc.get_pending("default:t1") is not None


def test_validate_and_answer_ok():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes"), ClarificationOption(id="no", label="No")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    payload = svc.validate_and_answer("default:t1", "c1", ["yes"], "today only")
    assert payload["selected_option_ids"] == ["yes"]
    assert payload["free_text"] == "today only"
    assert svc.get("default:t1", "c1").status == "answered"


def test_mark_answered_after_validate():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    payload = svc.validate_answer("default:t1", "c1", ["yes"], None)
    svc.mark_answered("default:t1", "c1", payload)
    assert svc.get("default:t1", "c1").status == "answered"
    assert svc.get_pending("default:t1") is None


def test_invalid_option_raises():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    with pytest.raises(ValueError, match="invalid"):
        svc.validate_answer("default:t1", "c1", ["nope"], None)


def test_duplicate_answer_raises():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    svc.validate_and_answer("default:t1", "c1", ["yes"], None)
    with pytest.raises(ValueError, match="already answered"):
        svc.validate_answer("default:t1", "c1", ["yes"], None)


def test_cancelled_validate_raises():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    svc.cancel_pending("default:t1")
    with pytest.raises(ValueError, match="already cancelled"):
        svc.validate_answer("default:t1", "c1", ["yes"], None)


def test_cancel_pending():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    cancelled = svc.cancel_pending("default:t1")
    assert cancelled.status == "cancelled"
    assert svc.get_pending("default:t1") is None

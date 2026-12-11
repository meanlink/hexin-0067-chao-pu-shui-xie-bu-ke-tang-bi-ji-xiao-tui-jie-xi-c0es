"""尺面刻度、补量名额与回单规则的纯函数规格测试（无需 PostgreSQL/Redis/环境变量）。"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from domain import fading_checks, rechecks, rulers  # noqa: E402


def test_thousand_mark_ghost_is_blocked():
    contrasts = rulers.normalise([140, 150, 160], 1000)
    assert contrasts == [140, 150, 160]
    assert fading_checks.classify(contrasts, 115, False) == "visible_ghost"


def test_five_hundred_mark_reads_the_same_cloth_the_same_way():
    # 同一块布换一把满刻度只有一半的尺：读数减半，归一后结论必须一致。
    contrasts = rulers.normalise([70, 75, 80], 500)
    assert contrasts == [140, 150, 160]
    assert fading_checks.classify(contrasts, 115, False) == "visible_ghost"


def test_clean_sample_passes_under_either_ruler():
    assert fading_checks.classify(rulers.normalise([40, 42, 41], 1000), 115, False) == "clean"
    assert fading_checks.classify(rulers.normalise([20, 21, 20], 500), 115, False) == "clean"


def test_illegible_full_scale_cannot_be_declared_clean():
    # 满刻度看不清时读数可能代表残影，不得判干净。
    assert fading_checks.decide([140, 150, 160], "ambiguous", False, 115) == "unverifiable"
    assert fading_checks.decide([40, 42, 41], "ambiguous", False, 115) == "unverifiable"


def test_wet_crossover_still_wins_over_an_illegible_scale():
    assert fading_checks.decide([40, 42, 41], "ambiguous", True, 115) == "edge_transfer"


def test_state_for_unverifiable_holds_the_strip():
    assert fading_checks.state_for("unverifiable") == "ruler_review"
    assert fading_checks.state_for("visible_ghost") == "retry"
    assert fading_checks.state_for("clean") == "ready"


def test_priority_prefers_the_larger_class_over_earlier_arrival():
    rows = [
        {"id": 1, "headcount": 3, "created_at": 1, "reference": "SMALL"},
        {"id": 2, "headcount": 30, "created_at": 2, "reference": "BIG"},
    ]
    ordered = rechecks.prioritise(rows)
    assert [row["id"] for row in ordered] == [2, 1]
    assert ordered[0]["rank"] == 1


def test_priority_breaks_ties_by_booking_order():
    rows = [
        {"id": 5, "headcount": 30, "created_at": 2, "reference": "LATE"},
        {"id": 4, "headcount": 30, "created_at": 1, "reference": "EARLY"},
    ]
    assert [row["id"] for row in rechecks.prioritise(rows)] == [4, 5]


def test_readings_cannot_exceed_the_full_scale():
    import pytest

    from core.errors import DomainError

    with pytest.raises(DomainError):
        rulers.normalise([600, 700, 800], 500)


def test_milli_conversion_rounds_and_handles_extremes():
    assert rulers.to_milli(1, 1000) == 1
    assert rulers.to_milli(1, 3) == 333
    assert rulers.to_milli(0, 500) == 0

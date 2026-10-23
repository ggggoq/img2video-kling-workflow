import pytest

from kling_workflow.models import ShotPlan


def test_shot_plan_rejects_duration_below_one():
    with pytest.raises(ValueError, match="至少 1 秒"):
        ShotPlan(index=1, duration=0, prompt="模特正面站立")


def test_shot_plan_accepts_one_second():
    plan = ShotPlan(index=1, duration=1, prompt="模特正面站立")

    assert (plan.index, plan.duration, plan.prompt) == (1, 1, "模特正面站立")

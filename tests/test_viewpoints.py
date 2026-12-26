import pytest

from toyota_telemetry import explore, planner

GUIDE = explore.load_guides()[0]

@pytest.mark.parametrize("text", ["un weekend con una bella vista", "posti panoramici", "a day with great views", "un belvedere", "o priveliste frumoasa"])
def test_viewpoint_words(text):
    assert "view" in planner.understand(text, GUIDE).categories


def test_a_scenic_road_is_still_a_drive():
    assert planner.understand("una strada panoramica", GUIDE).categories == ["drive"]

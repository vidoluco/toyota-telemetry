from toyota_telemetry import explore, planner, store


def state(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    explore.set_home(conn, "hub-bucuresti")
    return explore.state(conn)


def test_a_summer_weekend_says_where_the_tent_can_go(tmp_path):
    answer = planner.plan(state(tmp_path), text="un weekend in tenda", month=7)
    assert answer["understood"]["categories"] == ["tent"]
    first, last = answer["routes"][0]["days"]
    assert first["camps"] and last["camps"] == []
    assert all(c["km"] <= explore.CAMP_NIGHT_KM for c in first["camps"])


def test_no_tent_in_winter(tmp_path):
    view = state(tmp_path)
    answer = planner.plan(view, text="un weekend in tenda", month=12)
    assert not answer["routes"] and "Too cold for a tent in December" in answer["message"] and "May to September" in answer["message"]
    assert all(d["camps"] == [] for d in planner.plan(view, days=2, month=12)["routes"][0]["days"])


def test_without_a_tent_leaves_the_places_in(tmp_path):
    assert planner.plan(state(tmp_path), text="un weekend senza tenda", month=7)["routes"]

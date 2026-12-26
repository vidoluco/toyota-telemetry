from toyota_telemetry import explore, planner, store


def test_a_seen_place_comes_back_only_when_asked(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    explore.set_home(conn, "hub-bucuresti")
    place = "balea-lake-transfagarasan"

    def offered() -> bool:
        return place in planner.Planner(explore.state(conn), planner.Request(), start="hub-bucuresti", days=2, month=7, categories=[], area=[],
                                        include_seen=False, max_drive_h=None, avoid=[]).open

    assert offered()
    explore.mark_poi(conn, place, True)
    assert not offered()
    assert explore.mark_again(conn, place, True)["status"] == "seen"
    assert offered()
    explore.mark_again(conn, place, False)
    assert not offered()
    assert explore.mark_again(conn, "nowhere", True) is None

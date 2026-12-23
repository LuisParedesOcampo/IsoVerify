import pandas as pd
import pytest

import trends


def metrics(date, max_2d, gantry=0.4):
    return {"date": date, "max_2d": max_2d, "gantry_3d": gantry, "bb_size": 5.0, "n_images": 8}


def row(date, max_2d, machine="Linac1"):
    return trends.make_row(metrics(date, max_2d), machine, "LP", "", 1.0, 1.5)


@pytest.mark.parametrize("value, expected", [
    (0.4, trends.IN_TOLERANCE), (1.0, trends.IN_TOLERANCE),
    (1.0004, trends.OUT_OF_TOLERANCE), (1.5, trends.OUT_OF_TOLERANCE),
    (1.501, trends.ACTION_REQUIRED),
])
def test_limits(value, expected):
    assert trends.classify(value, 1.0, 1.5) == expected


def test_consecutive_results_are_all_kept_in_date_order():
    trend = trends.empty_trend()
    for r in (row("2026-01-03 07:00", 0.5), row("2026-01-01 07:00", 0.6), row("2026-01-02 07:00", 1.0004)):
        trend, added = trends.merge_trends(trend, r)
        assert added == 1
    assert list(trend["date"].str[:10]) == ["2026-01-01", "2026-01-02", "2026-01-03"]
    assert list(trend["pass_fail"]) == ["PASS", "FAIL", "PASS"]


def test_same_result_is_not_added_twice_but_other_machine_is():
    trend, _ = trends.merge_trends(trends.empty_trend(), row("2026-01-01 07:00", 0.5))
    trend, added = trends.merge_trends(trend, row("2026-01-01 07:00", 0.5))
    assert added == 0
    trend, added = trends.merge_trends(trend, row("2026-01-01 07:00", 0.5, "Linac2"))
    assert added == 1 and len(trend) == 2


def test_csv_round_trip():
    trend, _ = trends.merge_trends(row("2026-01-01 07:00", 0.5), row("2026-01-02 07:00", 1.2, "007"))
    loaded, warnings = trends.load_trend_csv(trend.to_csv(index=False).encode())
    assert warnings == []
    assert list(loaded["machine_id"]) == ["Linac1", "007"]
    assert trends.merge_trends(trend, loaded)[1] == 0


def test_csv_from_previous_version_still_loads():
    old = (b"date,machine_id,operator,max_2d_mm,gantry_iso_mm,tolerance_mm,pass_fail,bb_size_mm,n_images,notes\n"
           b"2026-02-01 10:30,Linac1,LP,0.512,0.3,1.0,PASS,5.0,8,\n")
    loaded, warnings = trends.load_trend_csv(old)
    assert warnings == [] and loaded["max_2d_mm"].tolist() == [0.512]
    assert len(trends.merge_trends(loaded, row("2026-02-02 10:30", 0.6))[0]) == 2


def test_csv_resaved_by_excel_in_spanish():
    data = "date;machine_id;max_2d_mm;notes\r\n3/02/2026 10:30;Linac1;0,512;revisión\r\n".encode("latin-1")
    loaded, warnings = trends.load_trend_csv(data)
    assert loaded["date"].tolist() == ["2026-02-03 10:30"]
    assert loaded["max_2d_mm"].tolist() == [0.512]
    assert loaded["notes"].tolist() == ["revisión"]
    assert len(warnings) == 1


def test_unreadable_rows_are_kept_but_not_plotted():
    data = b"date,machine_id,max_2d_mm\n2026-01-01,Linac1,0.5\nnot a date,Linac1,0.6\n2026-01-03,Linac1,\n"
    loaded, warnings = trends.load_trend_csv(data)
    assert len(loaded) == 3 and "2 row(s)" in warnings[0]
    assert len(trends.prepare_for_plot(loaded, "Linac1", 1.0, 1.5)) == 1


def test_csv_without_results_is_rejected():
    with pytest.raises(ValueError, match="max_2d_mm"):
        trends.load_trend_csv(b"date,foo\n2026-01-01,1\n")


def test_chart_builds_with_equal_limits_and_without_gantry():
    df = trends.prepare_for_plot(row("2026-01-01 07:00", 1.7), "Linac1", 1.0, 1.0)
    assert df["status"].tolist() == [trends.ACTION_REQUIRED]
    assert trends.build_chart(df, 1.0, 1.0, show_gantry=False).to_dict()["layer"]

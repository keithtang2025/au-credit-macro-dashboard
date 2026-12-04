"""Offline tests for the global labour log (no network)."""
import pandas as pd

from src.global_labour import SECTORS, ilo_period_to_date, jsonstat_to_frame, pick_age_total, sector_from_ilo


def test_period_parsing():
    assert str(ilo_period_to_date("2024Q1").date()) == "2024-03-31"
    assert str(ilo_period_to_date("2024M02").date()) == "2024-02-29"


def test_sections_grouped_into_a10():
    rows = [("AUS", "2024Q1", f"ECO_ISIC4_{s}", 10.0) for s in "ABCDEFGHIJKLMNOPQRSTU"]
    rows.append(("AUS", "2024Q1", "ECO_ISIC4_TOTAL", 210.0))
    ilo = pd.DataFrame(rows, columns=["ref_area", "time", "classif1", "obs_value"])
    out = sector_from_ilo(ilo).set_index("sector_code")["employed_thousands"]
    assert out["B-E"] == 40 and out["C"] == 10 and out["G-I"] == 30 and out["R-U"] == 40
    assert out["TOTAL"] == 210
    assert len(out) == len(SECTORS)


def test_missing_t_and_u_still_counts():
    rows = [("JPN", "2024Q1", f"ECO_ISIC4_{s}", 10.0) for s in "ABCDEFGHIJKLMNOPQRS"]
    ilo = pd.DataFrame(rows, columns=["ref_area", "time", "classif1", "obs_value"])
    out = sector_from_ilo(ilo).set_index("sector_code")["employed_thousands"]
    assert out["R-U"] == 20


def test_incomplete_sector_is_dropped():
    ilo = pd.DataFrame([("AUS", "2024Q1", "ECO_ISIC4_M", 5.0)], columns=["ref_area", "time", "classif1", "obs_value"])
    assert "M_N" not in set(sector_from_ilo(ilo)["sector_code"])


def test_jsonstat_flattening():
    js = {"id": ["geo", "time"], "size": [1, 2],
          "dimension": {"geo": {"category": {"index": {"EA20": 0}}},
                        "time": {"category": {"index": {"2024-Q1": 0, "2024-Q2": 1}}}},
          "value": {"0": 1.5, "1": 2.5}}
    df = jsonstat_to_frame(js)
    assert list(df["time"]) == ["2024-Q1", "2024-Q2"] and list(df["value"]) == [1.5, 2.5]


def test_age_preference():
    df = pd.DataFrame({"ref_area": ["USA", "USA", "AUS"],
                       "classif1": ["AGE_YTHADULT_YGE16", "AGE_AGGREGATE_TOTAL", "AGE_YTHADULT_YGE15"]})
    out = pick_age_total(df)
    assert set(out["classif1"]) == {"AGE_YTHADULT_YGE16", "AGE_YTHADULT_YGE15"}


def test_pmi_log_is_clean():
    from pathlib import Path
    from src.global_labour import check_pmi, latest_pmi
    df = pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "global" / "pmi_headline.csv", dtype={"month": str})
    assert check_pmi(df) == []
    best = latest_pmi(df)
    assert not best.duplicated(["month", "country_code", "series"]).any()


def test_aggregate_groups_for_countries_without_sections():
    rows = [("AUS", "2024Q1", c, v) for c, v in [("ECO_AGGREGATE_AGR", 3.0), ("ECO_AGGREGATE_MAN", 9.0),
            ("ECO_AGGREGATE_MEL", 4.0), ("ECO_AGGREGATE_CON", 12.0), ("ECO_AGGREGATE_MKT", 60.0),
            ("ECO_AGGREGATE_PUB", 40.0), ("ECO_AGGREGATE_TOTAL", 128.0)]]
    ilo = pd.DataFrame(rows, columns=["ref_area", "time", "classif1", "obs_value"])
    out = sector_from_ilo(ilo).set_index("sector_code")["employed_thousands"]
    assert out["B-E"] == 13 and out["C"] == 9 and out["G-N"] == 60 and out["O-U"] == 40 and out["TOTAL"] == 128
    assert "J" not in out.index


def test_coarse_groups_built_from_a10():
    from src.global_labour import add_coarse
    parts = ["G-I", "J", "K", "L", "M_N", "O-Q", "R-U"]
    df = pd.DataFrame({"country_code": "USA", "time": "2024Q1", "date": pd.Timestamp("2024-03-31"),
                       "country": "United States", "source": "x", "sector_code": parts,
                       "employed_thousands": [10.0] * len(parts)})
    out = add_coarse(df).set_index("sector_code")["employed_thousands"]
    assert out["G-N"] == 50 and out["O-U"] == 20

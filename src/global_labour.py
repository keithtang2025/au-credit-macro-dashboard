"""Employment by broad sector, and headline labour data, for Australia, the G7 and the euro area.

Sources (both free, no API key):
  * ILOSTAT (International Labour Organization) bulk API: quarterly employment by
    ISIC Rev.4 section, and monthly employment and unemployment rate, for AU, US,
    UK, DE, FR, IT, JP and CA.
  * Eurostat: euro area (EA21 from 2026, when Bulgaria joined) quarterly employment by A10 industry group from the
    national accounts, and the monthly unemployment rate.

ISIC sections are grouped into the A10 broad sectors that Eurostat publishes, so
every country is reported on the same 11 rows (10 sectors plus the total).
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import pandas as pd
import requests

TIMEOUT = 90
HEADERS = {"User-Agent": "au-credit-macro-dashboard (github.com/keithtang2025)"}

COUNTRIES = {
    "AUS": "Australia",
    "USA": "United States",
    "GBR": "United Kingdom",
    "DEU": "Germany",
    "FRA": "France",
    "ITA": "Italy",
    "JPN": "Japan",
    "CAN": "Canada",
}
EURO_AREA = ("EA21", "Euro area (21)")

# A10 broad sectors, keyed by Eurostat NACE code, with the ISIC Rev.4 sections in each.
# Manufacturing (C) is shown inside Industry and also on its own line, as Eurostat does.
SECTORS = [
    ("A", "Agriculture, forestry and fishing", ["A"]),
    ("B-E", "Industry (mining, manufacturing, utilities)", ["B", "C", "D", "E"]),
    ("C", "Manufacturing (part of industry)", ["C"]),
    ("F", "Construction", ["F"]),
    ("G-I", "Trade, transport, accommodation and food", ["G", "H", "I"]),
    ("J", "Information and communication", ["J"]),
    ("K", "Financial and insurance", ["K"]),
    ("L", "Real estate", ["L"]),
    ("M_N", "Professional, scientific and administrative services", ["M", "N"]),
    ("O-Q", "Public administration, education and health", ["O", "P", "Q"]),
    ("R-U", "Arts, recreation and other services", ["R", "S", "T", "U"]),
    ("TOTAL", "Total employment", None),
]
# Two coarser service groups that every country has, including Australia and Canada,
# which ILOSTAT only publishes in its aggregate groups.
COARSE = [
    ("G-N", "Market services (trade to admin services, G-N)", ["G-I", "J", "K", "L", "M_N"]),
    ("O-U", "Public, education, health and other services (O-U)", ["O-Q", "R-U"]),
]
SECTOR_NAMES = {code: name for code, name, _ in SECTORS} | {code: name for code, name, _ in COARSE}
LEVEL = {code: "A10" for code, _, _ in SECTORS} | {"G-N": "coarse", "O-U": "coarse"}
for code in ("A", "B-E", "C", "F", "TOTAL"):
    LEVEL[code] = "both"

# ILOSTAT aggregate groups -> sector codes (used where ISIC sections are not published)
ILO_AGGREGATE = {
    "ECO_AGGREGATE_AGR": ["A"],
    "ECO_AGGREGATE_MAN": ["C", "B-E"],
    "ECO_AGGREGATE_MEL": ["B-E"],
    "ECO_AGGREGATE_CON": ["F"],
    "ECO_AGGREGATE_MKT": ["G-N"],
    "ECO_AGGREGATE_PUB": ["O-U"],
    "ECO_AGGREGATE_TOTAL": ["TOTAL"],
}

ILO_URL = "https://rplumber.ilo.org/data/indicator/"
EUROSTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{dataset}"


@dataclass
class Fetch:
    """What a fetch returned, for the source report."""
    name: str
    ok: bool
    rows: int
    detail: str


# --------------------------------------------------------------------------
# ILOSTAT
# --------------------------------------------------------------------------

def ilostat(indicator: str, start_year: int, **params) -> pd.DataFrame:
    """Download one ILOSTAT indicator for the eight countries as a tidy frame of codes."""
    query = {
        "id": indicator,
        "ref_area": "+".join(COUNTRIES),
        "sex": "SEX_T",
        "timefrom": str(start_year),
        "type": "code",
        "format": ".csv",
        **params,
    }
    r = requests.get(ILO_URL, params=query, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    if df.empty or "obs_value" not in df.columns:
        raise ValueError(f"{indicator}: unexpected reply, columns {list(df.columns)[:10]}")
    return df


def ilo_period_to_date(period: str) -> pd.Timestamp:
    """'2024Q1' -> 2024-03-31, '2024M01' -> 2024-01-31, '2024' -> 2024-12-31."""
    p = str(period)
    if "Q" in p:
        y, q = p.split("Q")
        return pd.Period(year=int(y), quarter=int(q), freq="Q").end_time.normalize()
    if "M" in p:
        y, m = p.split("M")
        return pd.Period(year=int(y), month=int(m), freq="M").end_time.normalize()
    return pd.Period(year=int(p), freq="Y").end_time.normalize()


def sector_from_ilo(ilo: pd.DataFrame) -> pd.DataFrame:
    """Group ILOSTAT ISIC Rev.4 sections into the A10 sectors."""
    df = ilo[ilo["classif1"].astype(str).str.startswith("ECO_ISIC4_")].copy()
    df["section"] = df["classif1"].str.replace("ECO_ISIC4_", "", regex=False)
    total = ilo[ilo["classif1"].astype(str).isin(["ECO_ISIC4_TOTAL", "ECO_SECTOR_TOTAL", "ECO_AGGREGATE_TOTAL"])]
    out = []
    for code, _, sections in SECTORS:
        if sections is None:
            part = (total.sort_values("classif1").drop_duplicates(["ref_area", "time"])
                    [["ref_area", "time", "obs_value"]])
        else:
            part = (df[df["section"].isin(sections)]
                    .groupby(["ref_area", "time"], as_index=False)["obs_value"].sum(min_count=1))
            # a sector is only complete when every section in it is reported, except the
            # tiny T (households as employers) and U (extraterritorial bodies) that many
            # countries don't publish
            required = [x for x in sections if x not in ("T", "U")]
            n = (df[df["section"].isin(required)].groupby(["ref_area", "time"])["section"].nunique()
                 .rename("n").reset_index())
            part = part.merge(n, on=["ref_area", "time"])
            part = part[part["n"] == len(required)].drop(columns="n")
        part = part.assign(sector_code=code)
        out.append(part)
    res = pd.concat(out, ignore_index=True)
    res = res[res["ref_area"].isin(df["ref_area"].unique()) | (res["sector_code"] == "TOTAL")]
    # countries with no ISIC sections: use ILOSTAT's aggregate groups instead
    isic_areas = set(df["ref_area"].unique())
    agg = ilo[ilo["classif1"].astype(str).isin(ILO_AGGREGATE) & ~ilo["ref_area"].isin(isic_areas)]
    if not agg.empty:
        rows = [(r.ref_area, r.time, code, r.obs_value, r.classif1)
                for r in agg.itertuples() for code in ILO_AGGREGATE[r.classif1]]
        a = pd.DataFrame(rows, columns=["ref_area", "time", "sector_code", "obs_value", "classif1"])
        need = {"B-E": 2}
        n = a.groupby(["ref_area", "time", "sector_code"])["classif1"].nunique().rename("n").reset_index()
        a = a.groupby(["ref_area", "time", "sector_code"], as_index=False)["obs_value"].sum(min_count=1)
        a = a.merge(n, on=["ref_area", "time", "sector_code"])
        a = a[a.apply(lambda r: r["n"] >= need.get(r["sector_code"], 1), axis=1)].drop(columns="n")
        res = pd.concat([res[~res["ref_area"].isin(a["ref_area"].unique())], a], ignore_index=True)
    res["date"] = res["time"].map(ilo_period_to_date)
    res["country_code"] = res["ref_area"]
    res["country"] = res["ref_area"].map(COUNTRIES)
    res["employed_thousands"] = res["obs_value"].round(1)
    res["source"] = "ILOSTAT EMP_TEMP_SEX_ECO_NB_Q (ISIC Rev.4 sections, grouped to A10)"
    res.loc[~res["ref_area"].isin(isic_areas), "source"] = (
        "ILOSTAT EMP_TEMP_SEX_ECO_NB_Q (ILO aggregate groups; no A10 detail published)")
    return res


# --------------------------------------------------------------------------
# Eurostat (JSON-stat 2.0)
# --------------------------------------------------------------------------

def eurostat(dataset: str, params: list[tuple[str, str]]) -> pd.DataFrame:
    r = requests.get(EUROSTAT_URL.format(dataset=dataset), params=params, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code != 200:
        raise ValueError(f"HTTP {r.status_code}: {r.text[:200]}")
    return jsonstat_to_frame(r.json())


def jsonstat_to_frame(js: dict) -> pd.DataFrame:
    """Flatten a JSON-stat 2.0 dataset into one row per observation."""
    if "id" not in js:
        raise ValueError(f"Not a JSON-stat dataset: {str(js)[:300]}")
    ids, sizes = js["id"], js["size"]
    labels = []
    for dim in ids:
        index = js["dimension"][dim]["category"]["index"]
        order = sorted(index, key=index.get) if isinstance(index, dict) else list(index)
        labels.append(order)
    rows = []
    for key, value in js.get("value", {}).items():
        flat = int(key)
        coords = []
        for size in reversed(sizes):
            coords.append(flat % size)
            flat //= size
        coords.reverse()
        rows.append({dim: labels[i][c] for i, (dim, c) in enumerate(zip(ids, coords))} | {"value": value})
    return pd.DataFrame(rows)


def euro_area_sectors(start_year: int) -> pd.DataFrame:
    params = [("geo", EURO_AREA[0]), ("unit", "THS_PER"), ("s_adj", "SCA"), ("na_item", "EMP_DC"),
              ("sinceTimePeriod", f"{start_year}-Q1")] + [("nace_r2", c) for c, _, _ in SECTORS]
    df = eurostat("namq_10_a10_e", params)
    df["date"] = df["time"].map(lambda t: pd.Period(t.replace("-", ""), freq="Q").end_time.normalize())
    return pd.DataFrame({
        "date": df["date"], "time": df["time"].str.replace("-", ""), "country_code": EURO_AREA[0],
        "country": EURO_AREA[1], "sector_code": df["nace_r2"], "employed_thousands": df["value"].round(1),
        "source": "Eurostat namq_10_a10_e (employment, domestic concept, seasonally and calendar adjusted)",
    })


def euro_area_unemployment(start_year: int) -> pd.DataFrame:
    # Try the main dataset, then the euro indicators table; record why each attempt failed.
    attempts = [
        ("une_rt_m", [("geo", "EA21"), ("s_adj", "SA"), ("age", "TOTAL"), ("sex", "T"), ("unit", "PC_ACT")]),
        ("une_rt_m", [("geo", "EA"), ("s_adj", "SA"), ("age", "TOTAL"), ("sex", "T"), ("unit", "PC_ACT")]),
    ]
    notes, df = [], pd.DataFrame()
    for dataset, params in attempts:
        try:
            df = eurostat(dataset, params)
        except Exception as e:  # noqa: BLE001
            notes.append(f"{dataset} {params}: {repr(e)[:200]}")
            continue
        if "unit" in df.columns:
            df = df[df["unit"].astype(str).str.startswith("PC_ACT")]
        if not df.empty:
            break
        notes.append(f"{dataset} {params}: no observations")
    if df.empty:
        raise ValueError("; ".join(notes))
    df["date"] = df["time"].map(lambda t: pd.Period(str(t).replace("M", "-"), freq="M").end_time.normalize())
    df = df[df["date"].dt.year >= start_year]
    return pd.DataFrame({"date": df["date"], "country_code": EURO_AREA[0], "country": EURO_AREA[1],
                         "measure": "unemployment_rate_pct", "value": df["value"],
                         "seasonal_adjustment": "SA", "source": "Eurostat une_rt_m"})


# --------------------------------------------------------------------------
# Builders
# --------------------------------------------------------------------------

def build_sectors(start_year: int = 2010) -> tuple[pd.DataFrame, list[Fetch]]:
    log, parts = [], []
    try:
        ilo = ilostat("EMP_TEMP_SEX_ECO_NB_Q", start_year)
        parts.append(sector_from_ilo(ilo))
        codes = (ilo.assign(k=ilo["classif1"].astype(str).str.extract(r"^(ECO_[A-Z]+\d?)")[0])
                 .groupby("ref_area")["k"].agg(lambda v: "/".join(sorted(set(v.dropna())))))
        log.append(Fetch("ILOSTAT quarterly employment by sector", True, len(ilo),
                         f"latest: {ilo['time'].max()}; classifications by country: "
                         + "; ".join(f"{k} {v}" for k, v in codes.items())))
    except Exception as e:  # noqa: BLE001 - every failure goes into the report
        log.append(Fetch("ILOSTAT quarterly employment by sector", False, 0, repr(e)[:400]))
    try:
        ea = euro_area_sectors(start_year)
        parts.append(ea)
        log.append(Fetch("Eurostat euro area employment by sector", True, len(ea), f"latest: {ea['time'].max()}"))
    except Exception as e:  # noqa: BLE001
        log.append(Fetch("Eurostat euro area employment by sector", False, 0, repr(e)[:400]))
    if not parts:
        return pd.DataFrame(), log
    df = pd.concat(parts, ignore_index=True)
    df = add_coarse(df)
    df["period"] = df["time"].astype(str)
    df["sector"] = df["sector_code"].map(SECTOR_NAMES)
    df = df.dropna(subset=["employed_thousands"])
    df["level"] = df["sector_code"].map(LEVEL)
    df = df[["date", "period", "country_code", "country", "level", "sector_code", "sector",
             "employed_thousands", "source"]]
    df = df.sort_values(["country_code", "sector_code", "date"]).reset_index(drop=True)
    # year-on-year change, by country and sector
    df["yoy_change_pct"] = (df.groupby(["country_code", "sector_code"])["employed_thousands"]
                            .pct_change(4, fill_method=None) * 100).round(2)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df, log


def add_coarse(df: pd.DataFrame) -> pd.DataFrame:
    """Add the G-N and O-U groups from A10 rows wherever every part is present."""
    extra = []
    keys = ["country_code", "time"]
    for code, _, parts in COARSE:
        have = df[df["sector_code"].isin(parts)]
        g = have.groupby(keys).agg(employed_thousands=("employed_thousands", "sum"),
                                   n=("sector_code", "nunique"), date=("date", "first"),
                                   country=("country", "first"), source=("source", "first"))
        g = g[g["n"] == len(parts)].drop(columns="n").reset_index()
        already = df[df["sector_code"] == code][keys]
        g = g.merge(already, on=keys, how="left", indicator=True)
        g = g[g["_merge"] == "left_only"].drop(columns="_merge")
        extra.append(g.assign(sector_code=code))
    return pd.concat([df] + extra, ignore_index=True)


def pick_age_total(df: pd.DataFrame) -> pd.DataFrame:
    """Keep one working-age total per country: 15+ where published, else 16+, else the aggregate."""
    pref = ["AGE_YTHADULT_YGE15", "AGE_YTHADULT_YGE16", "AGE_AGGREGATE_TOTAL"]
    df = df[df["classif1"].isin(pref)].copy()
    df["rank"] = df["classif1"].map({c: i for i, c in enumerate(pref)})
    best = df.groupby("ref_area")["rank"].transform("min")
    return df[df["rank"] == best]


def build_headline(start_year: int = 2010) -> tuple[pd.DataFrame, list[Fetch]]:
    log, parts = [], []
    for indicator, measure in [("EMP_TEMP_SEX_AGE_NB_M", "employed_thousands"),
                               ("UNE_DEAP_SEX_AGE_RT_M", "unemployment_rate_pct")]:
        try:
            df = pick_age_total(ilostat(indicator, start_year))
            parts.append(pd.DataFrame({
                "date": df["time"].map(ilo_period_to_date), "country_code": df["ref_area"],
                "country": df["ref_area"].map(COUNTRIES), "measure": measure, "value": df["obs_value"],
                "seasonal_adjustment": "As published by ILOSTAT (often not SA)",
                "source": f"ILOSTAT {indicator} ({df['classif1'].iloc[0] if len(df) else ''})"}))
            log.append(Fetch(f"ILOSTAT {indicator}", True, len(df),
                             f"countries: {sorted(df['ref_area'].unique())}; latest: {df['time'].max()}"))
        except Exception as e:  # noqa: BLE001
            log.append(Fetch(f"ILOSTAT {indicator}", False, 0, repr(e)[:400]))
    try:
        parts.append(euro_area_unemployment(start_year))
        log.append(Fetch("Eurostat euro area unemployment rate", True, len(parts[-1]), "monthly, SA"))
    except Exception as e:  # noqa: BLE001
        log.append(Fetch("Eurostat euro area unemployment rate", False, 0, repr(e)[:400]))
    if not parts:
        return pd.DataFrame(), log
    df = pd.concat(parts, ignore_index=True).dropna(subset=["value"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df.sort_values(["country_code", "measure", "date"]).reset_index(drop=True), log


# --------------------------------------------------------------------------
# PMI (hand-maintained from S&P Global's free monthly releases)
# --------------------------------------------------------------------------

PMI_COLUMNS = ["month", "country_code", "country", "series", "value", "release", "source"]
PMI_SERIES = {"manufacturing", "services", "composite"}


def check_pmi(df: pd.DataFrame) -> list[str]:
    """Return a list of problems in the PMI log (empty list = clean)."""
    problems = []
    if list(df.columns) != PMI_COLUMNS:
        return [f"columns should be {PMI_COLUMNS}, got {list(df.columns)}"]
    bad_series = set(df["series"]) - PMI_SERIES
    if bad_series:
        problems.append(f"unknown series: {sorted(bad_series)}")
    if not df["release"].isin(["flash", "final"]).all():
        problems.append("release must be 'flash' or 'final'")
    if not pd.to_numeric(df["value"], errors="coerce").between(0, 100).all():
        problems.append("every value must be a number between 0 and 100")
    if not df["month"].astype(str).str.fullmatch(r"\d{4}-\d{2}").all():
        problems.append("month must look like 2026-11")
    dup = df[df.duplicated(["month", "country_code", "series", "release"], keep=False)]
    if not dup.empty:
        problems.append(f"duplicate rows: {dup[['month', 'country_code', 'series', 'release']].values.tolist()}")
    return problems


def latest_pmi(df: pd.DataFrame) -> pd.DataFrame:
    """One value per month, country and series: the final where it exists, else the flash."""
    order = df.assign(rank=df["release"].map({"final": 0, "flash": 1}))
    return (order.sort_values("rank").drop_duplicates(["month", "country_code", "series"])
            .drop(columns="rank").sort_values(["country_code", "series", "month"]))

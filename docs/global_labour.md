# Global labour and PMI log

Employment by broad sector, headline labour data and headline PMIs for Australia, the G7 and the euro area. Files are in `data/global/`.

| File | Frequency | What it holds | Updated by |
|---|---|---|---|
| `employment_by_sector.csv` | Quarterly, from 2010 | Employed persons (thousands) by broad sector plus the total, with year-on-year % change | GitHub Action, weekly |
| `labour_headline.csv` | Monthly, from 2010 | Employed persons (AU, US, CA, JP) and unemployment rate (all, plus euro area) | GitHub Action, weekly |
| `pmi_headline.csv` | Monthly | Manufacturing, services and composite PMI, flash and final | By hand |
| `source_report.md` | Each run | What every source returned, latest period per country, PMI checks | GitHub Action |
| `refresh_log.csv` | Each run | One row per run | GitHub Action |

## Sectors

ISIC Rev.4 sections are grouped into Eurostat's A10 industry groups, so every country has the same rows:

| Code | Sector | ISIC sections |
|---|---|---|
| A | Agriculture, forestry and fishing | A |
| B-E | Industry (mining, manufacturing, utilities) | B, C, D, E |
| C | Manufacturing (part of industry) | C |
| F | Construction | F |
| G-I | Trade, transport, accommodation and food | G, H, I |
| J | Information and communication | J |
| K | Financial and insurance | K |
| L | Real estate | L |
| M_N | Professional, scientific and administrative services | M, N |
| O-Q | Public administration, education and health | O, P, Q |
| R-U | Arts, recreation and other services | R, S, T, U |
| TOTAL | Total employment | all |

Two coarser groups are added for every economy, so all nine can be compared on one basis:

| Code | Sector | Built from |
|---|---|---|
| G-N | Market services (trade to admin services) | G-I, J, K, L, M_N |
| O-U | Public, education, health and other services | O-Q, R-U |

The `level` column says which set a row belongs to: `A10` (detailed), `coarse` (G-N, O-U) or `both` (A, B-E, C, F, TOTAL). For a like-for-like comparison across all countries, filter to `level` in (`coarse`, `both`).

**Australia and Canada** are only published by ILOSTAT in its aggregate groups, so they have the coarse level but not the A10 detail (no J, K, L and so on).

C is a subset of B-E, so don't add both. A sector is left out for a quarter unless every section in it is reported (the tiny T and U sections are optional). Sector rows can lag the total by a quarter.

## Sources and caveats

- **ILOSTAT** (`EMP_TEMP_SEX_ECO_NB_Q`, `EMP_TEMP_SEX_AGE_NB_M`, `UNE_DEAP_SEX_AGE_RT_M`) for AU, US, UK, DE, FR, IT, JP and CA. These are labour force survey counts as ILOSTAT publishes them, often not seasonally adjusted, so compare like quarters (yoy) rather than quarter on quarter. ILOSTAT lags the national releases by one to two quarters.
- **Monthly headline gaps:** ILOSTAT's monthly employment covers only AU, US, CA and JP, and its monthly UK unemployment series stops in 2020. Use the quarterly totals in the sector file for the UK.
- **Eurostat** for the euro area (code EA21: Bulgaria joined in January 2026, and the whole back series is on the 21-country basis): `namq_10_a10_e` (national accounts employment, seasonally and calendar adjusted) and `une_rt_m` (unemployment rate, SA). Euro area sector numbers are on a national accounts basis, so they are not exactly comparable with the survey-based country rows.
- **PMI** is S&P Global's data. Headlines are free in its monthly press releases, but its terms restrict redistributing the data. This repository is public, so consider moving `pmi_headline.csv` somewhere private if the log grows.

## Monthly PMI routine

1. Around the 21st to 24th: flash PMIs (AU, US, UK, euro area, DE, FR, JP). Add rows with `release` = `flash`.
2. First three business days of the next month: finals for all nine economies, including Italy and Canada (manufacturing only for Canada). Add rows with `release` = `final`. Keep the flash rows: the pair shows the revision.
3. Push. The weekly Action checks the file (columns, 0 to 100 values, no duplicates) and lists any month still on flash in `source_report.md`.

Use `latest_pmi()` in `src/global_labour.py` to get one value per month and series, final where available.

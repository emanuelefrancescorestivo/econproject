# Data sources

A row is "verified" only after a file has been opened and its schema recorded here.

## Access log (2026-10-01, from the cloud development container)

| Source | Status |
|---|---|
| OpenBilanci (openbilanci.it) | **verified**: territory list and harmonised accounts JSON, see below |
| ISTAT municipality list (www.istat.it) | **verified**: `itcorr.sources.istat` |
| OpenBDAP portal (openbdap.rgs.mef.gov.it) | **verified 2026-12-03**: bulk zips of every municipality's harmonised year-end accounts and synthetic indicators, per region and year, 2016-2025 (`itcorr.sources.bdap`, `scripts/fetch_bdap.py`); the main source from then on |
| BDAP open-data catalogue (bdap-opendata.rgs.mef.gov.it) | allowed since 2026-12, but **down at the source**: HTTP 500, its database refusing connections; reported offline since 2026-09-03 (dataciviclab/bilancio-pubblico issue 25) |
| Corte dei conti (www.corteconti.it) | reachable; the judgments database is on banchedati.corteconti.it, **blocked by the network policy** |
| SIOPE (www.siope.it) | reachable; query interface only, no bulk files found yet |
| Ministry of the Interior: Finanza Locale, elezionistorico | **refused by the site** ("Access Denied" to cloud addresses): download from a personal computer |
| ANAC open data (dati.anticorruzione.it) | **refused by the site's firewall** ("Request Rejected"): download from a personal computer |
| Supreme Court archive (www.italgiure.giustizia.it) | **connection reset by the site**: download from a personal computer |

## OpenBDAP, as verified

Downloaded 2026-12-03 (`scripts/fetch_bdap.py`, three passes; it prints this
count at the end): municipalities with a spending table, per year.

| year | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|
| municipalities | 7,602 | 7,773 | 7,679 | 7,887 | 7,879 | 7,877 | 7,863 | 7,833 | 7,808 | 7,683 |

Gaps worth knowing: Valle d'Aosta has 1 municipality in 2016 and 67 to 74
after; Sicily falls from 384 (2019) to 282 (2025) and Calabria from 404 (2019)
to 368 (2025), late or missing filings (AUDIT 15). 4.7 GB of zips, 1.1 GB of
extracted tables, all under data/ and not committed.

See the docstring of `itcorr.sources.bdap` for the details checked: two zips per
region and year (accounts 16.8 MB and indicators 3.8 MB for Calabria 2019), 96
and 16 members, semicolon CSVs in UTF-8 or cp1252, municipalities as entity type
`ELCOMU`, the ISTAT code as province code plus municipality code. The accounts
give commitments (*impegni*) and payments separately, so AUDIT item 10 is
settled for this source. Licence not found on the portal without its script;
data is not committed.

## OpenBilanci, as verified (superseded by OpenBDAP for the panel)

- Territories: `https://openbilanci.it/search/territori?q=` returns all 8,227
  municipalities known to the site, including abolished ones, with slug, name,
  province and the Ministry's finloc code.
- Accounts: `https://openbilanci.it/armonizzati/bilanci/<slug>/<entrate|spese>/dettaglio.json?year=Y&type=consuntivo`,
  2016 to 2022. A tree of items with euros and euros per inhabitant. In a
  random sample of 15 municipalities for 2019 (`scripts/fetch_openbilanci.py
  --sample 15 --years 2019`), 14 had accounts, each with the same 39 revenue
  and 367 expenditure nodes (31 and 272 leaves); one answered `null`.
- Crosswalk to ISTAT codes (same script), recomputed 2026-12-03 after AUDIT 14:
  7,702 territories match on name and province, 155 on a unique name within the
  same region, 1 on the first part of a bilingual name; 369 match nothing, mostly
  municipalities abolished by mergers (AUDIT item 9). (Before the fix: 7,609,
  247, 1 and 370.)
- Not yet known: whether the amounts are commitments (*competenza*) or cash
  (*cassa*) (AUDIT item 10). Licence CC BY-NC-SA 4.0; data is not committed.

## Predictors: municipal budgets (the paper's X)

| Source | Holder | Expected content | To verify |
|---|---|---|---|
| Certificati di conto consuntivo | Ministero dell'Interno, Finanza Locale | Year-end accounts per municipality, detailed items | years covered, file format, item codes over time |
| BDAP | MEF, Ragioneria Generale dello Stato | Harmonised budgets after d.lgs. 118/2011 | first usable year, bulk download |
| SIOPE | MEF / Banca d'Italia | Payments and receipts by code, per entity | municipal coverage, frequency, history |
| OpenBilanci | openpolis | Harmonised historical series built from the above | licence, how items were mapped |

Known issue: the accounting harmonisation (d.lgs. 118/2011, in force for
municipalities around 2015-2016) changes the chart of accounts. Options: separate
models before and after, a crosswalk, or a post-2016 sample only. Decide after
seeing the items.

## Label: corruption events

| Source | Unit | Pros | Cons |
|---|---|---|---|
| Court of Auditors (Corte dei conti) judgments | case | public texts, municipal administrators, dated conduct | fiscal damage, not always a corruption offence |
| Supreme Court criminal judgments (SentenzeWeb) | case | final, offence articles stated | long lags; coverage of the free archive to check |
| News archives (national agencies, local press) | episode | early, broad | coverage depends on media attention: another selection layer |
| Police archive (SDI) crime data | municipality-year | what de Blasio et al. used | not public; data agreement needed |
| ANAC supervisory decisions | contract / entity | procurement-specific | not a criminal finding |

Text sources are coded into events with the codebook (docs/CODEBOOK.md), by hand
on a sample first, then with an LLM validated against the hand-coded sample.

## Other covariates

- Mayors, parties and terms: Anagrafe degli amministratori locali (Ministero
  dell'Interno).
- Election results: Eligendo / historical election archive (Ministero dell'Interno).
- Population, demographics: ISTAT. Taxable income by municipality: MEF.
- Mafia-related council dismissals (art. 143 TUEL), 2016-2025: **built**,
  `data/labels/dismissals_art143_2016_2025.csv` by `scripts/build_dismissals.py`,
  from the Interior Minister's yearly reports to Parliament (PDFs on interno.gov.it
  and dait.interno.gov.it, reachable from the container). 134 dismissals of 128
  municipalities; every year's count equals the count its report states. Four
  corrections and one unresolved date are listed in the script with their
  evidence. The label of the warm-up replication (ROADMAP step 2) and a
  covariate of the main one.

## Domains to allow in the cloud environment

finanzalocale.interno.gov.it, dait.interno.gov.it, elezionistorico.interno.gov.it,
openbdap.rgs.mef.gov.it, siope.it, openbilanci.it, dati.anticorruzione.it,
istat.it, corteconti.it, italgiure.giustizia.it.

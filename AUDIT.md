# Audit log

Open items, known limitations and decisions. Add an item when a defect or doubt
is found, before or with the fix.

1. **Novelty.** Iezzi and Pauselli (2025) and Campedelli et al. (2024) read in
   full (docs/LITERATURE.md). Neither evaluates with municipalities kept apart
   between training and test; the first takes negatives only from
   low-incidence provinces, the second splits municipality-years at random and
   selects models on test-set recall. Within-area discrimination of *when*,
   not *where*, is the open question. de Blasio et al. (2022) still known from
   the abstract only. Status: open for that one.
2. **Data access.** OpenBilanci and ISTAT verified; the rest is logged in
   docs/DATA.md. Status: open for the label sources.
3. **abuso d'ufficio.** Excluded from the narrow label as closer to "broad"
   mismanagement; its 2024 repeal is recalled, not checked against the statute.
   Status: open.
4. **Inner selection metric.** The paper does not state it; AUC-ROC is used.
   Status: decision, revisit if the replication package says otherwise.
5. **Refit without early stopping.** The outer refit uses the mean best iteration
   of the inner folds. Status: decision.
6. **Split-count importance** (the paper's measure) favours continuous,
   high-cardinality features. Report SHAP alongside. Status: open, SHAP not yet
   added.
7. **No resampling.** SMOTE and similar are not offered: they distort
   probabilities, which the policy simulation reads as rates
   (van den Goorbergh et al., JAMIA 2022). Class weights only. Status: decision.
8. **2005-2015 accounts.** OpenBilanci offers them under the pre-harmonisation
   scheme, through a route not reachable from the development container. The
   first sample is therefore 2016-2022, which also avoids the 2015-2016
   accounting break. Status: open.
9. **Abolished municipalities.** 370 OpenBilanci territories have no ISTAT code
   in the current list, mostly municipalities merged since. A panel that spans a
   merger needs ISTAT's register of administrative changes. Status: open.
10. **Amounts.** OpenBilanci's figures were never pinned down as commitments or
    cash. The panel now comes from OpenBDAP, whose tables give commitments
    (*Impegni*) and payments in separate columns; we use commitments, as Iezzi
    and Pauselli do (docs/LITERATURE.md). Status: settled for OpenBDAP.
11. **Crosswalk false matches.** A name-only match first mapped Calliano (AT),
    since renamed, onto Calliano (TN). Fixed by requiring the same region (from
    the finloc code); covered by a test. Status: fixed.
12. **BDAP open-data catalogue down.** Found 2026-12-03: every page HTTP 500,
    its CKAN API reporting its database refusing connections. The OpenBDAP
    portal's bulk zips are used instead. Status: worked around.
13. **ISTAT codes from OpenBDAP.** Province code plus municipality code matched
    ISTAT's current list for all 404 Calabrian municipalities in 2019, but on the
    full panel about 370 rows a year did not match: every Sardinian municipality
    carries the pre-reform province codes 112 to 119. `bdap.harmonise_codes`
    repairs a code ISTAT does not know by the municipality's name within its
    region; 3 municipality-years in all stay unmatched (`scripts/build_panel.py`
    prints the count). Status: fixed.
14. **Naples read as missing.** `load_municipalities` let pandas read the
    province abbreviation "NA" (Naples) as a missing value, so the 92
    municipalities of Naples had no province: found 2026-12-03 when Marano di
    Napoli failed to match while building the dismissals list. The OpenBilanci
    crosswalk counts in docs/DATA.md (7,609 / 247 / 1 / 370) were computed with
    the defect and must be recomputed. Fixed (`keep_default_na=False`) with a
    test. Recomputed the same day: 7,702 / 155 / 1 / 369, and the finloc region
    check on 7,480 rows (7 disagree). Status: fixed.
15. **Missing accounts may not be missing at random.** Sicily's municipalities
    with accounts fall from 384 (2019) to 282 (2025), Calabria's from 404 to 368,
    and the regions with the most dismissals are the ones with the most gaps.
    A dismissed council, or one in financial distress, may file late or not at
    all, so dropping municipality-years without accounts could drop positives
    selectively. Before modelling: tabulate filing against dismissal and treat
    "no accounts filed" as information, not as a row to delete. Measured by
    `scripts/warmup_dismissals.py`: 0.929 of the councils dismissed 2017-2025
    had filed the previous year's accounts, against 0.986 of all
    municipality-years; the warm-up drops the rest, positives included.
    Status: open; a "not filed" row with its own indicator is the next step.

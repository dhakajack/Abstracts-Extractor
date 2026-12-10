# Reference resources: provenance and licenses

[Project overview](../README.md) · [Third-party notices](../THIRD_PARTY_NOTICES.md)

These files have different origins. The project's [MIT software license](../LICENSE)
does not supersede third-party data licenses. The ChEMBL-derived contents of the
three named vocabulary exports below are supplied under
[CC BY-SA 3.0 Unported](https://creativecommons.org/licenses/by-sa/3.0/), with
[full terms](https://creativecommons.org/licenses/by-sa/3.0/legalcode).

Source: [ChEMBL, EMBL-EBI](https://www.ebi.ac.uk/chembl/). Adaptation: oncology
indication selection, name/alias normalization, matching exclusions and compact
TSV export for conference-title analysis. These are project adaptations, not
an official ChEMBL distribution. The upstream release and exact retrieval dates
are unknown. See the [complete attribution, scientific citation and input-specific
terms](../THIRD_PARTY_NOTICES.md#chembl-derived-reference-data). When redistributing
a standalone vocabulary, accompany it with this provenance and the linked notices;
do not assume the TSV carries attribution internally.

## Resource inventory

| Resource | Purpose and provenance | License scope |
| --- | --- | --- |
| [drugs_chembl_cancer.tsv](drugs_chembl_cancer.tsv) | Filtered ChEMBL oncology matching vocabulary, 3,912 rows | ChEMBL-derived contents: CC BY-SA 3.0 |
| [drugs_chembl_cancer_all_phases.tsv](drugs_chembl_cancer_all_phases.tsv) | Alternate ChEMBL-derived vocabulary, 3,916 rows; exact build options unrecorded | ChEMBL-derived contents: CC BY-SA 3.0 |
| [drugs_chembl_cancer_all_phases_v6_smoke.tsv](drugs_chembl_cancer_all_phases_v6_smoke.tsv) | Named smoke artifact, 3,912 rows; currently byte-identical to the main vocabulary | ChEMBL-derived contents: CC BY-SA 3.0; filename does not establish a release or small sample |
| [drugs_sample.tsv](drugs_sample.tsv) | Project-maintained 14-row name/alias example, committed with the initial vocabulary tooling; no upstream source/retrieval record | MIT for project-authored example structure/selection; underlying name/alias source is unrecorded, not asserted to be a licensed ChEMBL export |
| [drug_blocklist.tsv](drug_blocklist.tsv) | Curated project matching exclusions, reasons, names and ChEMBL identifiers | MIT for independently authored rules/reasons; identifiers refer to external data and do not relicense it |
| [biology_target_blocklist.txt](biology_target_blocklist.txt) | Project-authored prefix/exact matching rules for biological target terms | MIT for project-authored rules |
| [citeline_name_aliases.tsv](citeline_name_aliases.tsv) | Curated investigator-name exception mapping; separate contact-matching workflow | Project-authored mapping under MIT; personal-data/service considerations are separate and outside this ChEMBL review |

The sample and exclusion files are not output by `write_tsv`; no bulk ChEMBL
extract is inferred merely from a drug name or identifier. Their history does
not prove an upstream source for every factual name. Retain that uncertainty
when making a separate distribution rather than assigning a blanket data license
to the directory. Test fixtures use hand-assembled small examples, including
real drug names/identifiers and synthetic records; they are not committed API
response dumps. This review did not relicense those fixtures as a database.

## Committed vocabulary provenance

Known Git evidence (dates are commit author dates, **not retrieval dates**):

| File | First recorded commit | Latest file change |
| --- | --- | --- |
| Main vocabulary | `829b4f9`, 10 May 2026 | `7dee130`, 25 May 2026 |
| `all_phases` vocabulary | `d721e9e`, 15 May 2026 | Same commit |
| `all_phases_v6_smoke` vocabulary | `80608a6`, 20 May 2026 | Same commit |

The main file was first committed with `tools/build_drug_vocabulary.py`; its
later change modifies alias eligibility. The source/API mechanism and
transformations are supported by that tooling and file columns. An exact build
command, retrieval timestamp and ChEMBL release were not saved with the files.
Filenames alone do not prove `--include-all-phases` or any other parameters.
The current generator's defaults are documented in [Analysis](../docs/ANALYSIS.md),
not retroactively asserted as historical commands.

SHA-256 of the current committed files, recorded during this review:

| File | SHA-256 |
| --- | --- |
| `drugs_chembl_cancer.tsv` | `066a3d09f6c5de94066c029176d1a889431547d26506d98b8500e3975997ad26` |
| `drugs_chembl_cancer_all_phases.tsv` | `102de03d87b86c24cbec49a3c04d48a6bfab6368f214600f9453385d7a51e470` |
| `drugs_chembl_cancer_all_phases_v6_smoke.tsv` | `066a3d09f6c5de94066c029176d1a889431547d26506d98b8500e3975997ad26` |

The checksums identify these bytes; they do not prove an upstream release or
scientific completeness. No release-specific DOI can presently be assigned.
The main and smoke filenames being identical in content is recorded as an
inventory observation, not resolved by deleting or regenerating either file.

## Generated and mixed-source data

`tools/build_drug_vocabulary.py` accesses ChEMBL's live REST service. Optional
EFO/OLS identifier expansion helps select oncology indications; wordfreq helps
exclude common aliases. OLS responses are not copied as an ontology into these
TSVs. Frequency values are absent from TSVs, but SQLite retains `english_zipf`
and some score-bearing reasons. That output therefore needs a separate
[mixed-source redistribution review](../THIRD_PARTY_NOTICES.md#word-frequency-data-and-mixed-source-sqlite-outputs).
No blanket CC BY-SA 3.0 license is assigned to all SQLite fields or raw caches.

SQLite, raw responses and other generated files belong under ignored `data/`;
none of those ChEMBL artifacts is currently tracked. Their absence from Git does
not remove obligations if users later publish them. Future builds should carry
the [recommended provenance manifest](../THIRD_PARTY_NOTICES.md#provenance-gaps-and-recommended-future-manifests).
No such manifest is currently emitted, and none was fabricated for these files.

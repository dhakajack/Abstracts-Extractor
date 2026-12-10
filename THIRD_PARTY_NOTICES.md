# Third-party reference data notices

Reviewed 10 December 2026. The independently developed Abstracts-Extractor
software remains licensed under the [MIT license](LICENSE). Third-party data
retain their own terms; MIT does not replace them. This document covers the
ChEMBL vocabulary pipeline, not a complete inventory of all software dependencies
or external conference/commercial services.

## ChEMBL-derived reference data

Source: [ChEMBL](https://www.ebi.ac.uk/chembl/), maintained by the European
Molecular Biology Laboratory's European Bioinformatics Institute (EMBL-EBI).

The ChEMBL-derived contents of these adapted oncology vocabularies are
redistributed under **Creative Commons Attribution-ShareAlike 3.0 Unported
(CC BY-SA 3.0)**:

- [resources/drugs_chembl_cancer.tsv](resources/drugs_chembl_cancer.tsv)
- [resources/drugs_chembl_cancer_all_phases.tsv](resources/drugs_chembl_cancer_all_phases.tsv)
- [resources/drugs_chembl_cancer_all_phases_v6_smoke.tsv](resources/drugs_chembl_cancer_all_phases_v6_smoke.tsv)

[License summary](https://creativecommons.org/licenses/by-sa/3.0/) ·
[Full legal terms](https://creativecommons.org/licenses/by-sa/3.0/legalcode).
ChEMBL confirms this license in its
[data licensing documentation](https://chembl.gitbook.io/chembl-interface-documentation/about#data-licensing)
and [licensing FAQ](https://chembl.gitbook.io/chembl-interface-documentation/frequently-asked-questions/general-questions#can-you-provide-more-details-on-licensing).
These files are application-specific adaptations, not official ChEMBL releases
or an endorsement of this project by EMBL-EBI.

When redistributing these reference data, retain attribution to ChEMBL/EMBL-EBI,
its source URL, this modification notice, and the license notice/link. Preserve
supplied copyright, licensing and warranty notices. Identify further changes;
distribute adaptations under applicable share-alike terms rather than MIT, and
do not impose additional restrictions that conflict with those terms. The
legal code governs, including its distinctions between adaptations and
collections. This does not relicense independently developed project software.

ChEMBL's [attribution guidance](https://chembl.github.io/chembl-licensing/)
also requests the database release. **The release used for these files was not
recorded and has not been established.** Do not substitute today's release or
infer a ChEMBL version from `v6_smoke` in a filename. Known commit dates,
checksums and the limits of the build record are in the
[resource inventory](resources/README.md#committed-vocabulary-provenance).

### Scientific citation

The database paper listed in ChEMBL's
[dedicated citation section](https://chembl.gitbook.io/chembl-interface-documentation/frequently-asked-questions/general-questions#the-publications-used-to-cite-chembl-are)
and on its website is:

Zdrazil B, Felix E, Hunter F, Manners EJ, Blackshaw J, Corbett S, de Veij M,
Ioannidis H, Lopez DM, Mosquera JF, Magarinos MP, Bosc N, Arcila R, Kizilören T,
Gaulton A, Bento AP, Adasme MF, Monecke P, Landrum GA, Leach AR.
**The ChEMBL Database in 2023: a drug discovery platform spanning multiple
bioactivity data types and time periods.** *Nucleic Acids Research*. 2024;
52(D1):D1180–D1192. DOI:
[10.1093/nar/gkad1004](https://doi.org/10.1093/nar/gkad1004).
[Publication](https://academic.oup.com/nar/article/52/D1/D1180/7337608).

This describes the database; it does not identify this vocabulary's source
release. ChEMBL publishes separate
[release DOIs](https://chembl.gitbook.io/chembl-interface-documentation/downloads#chembl-database-release-dois).
No release DOI is assigned here because the historical release is unknown.

### Transformations and component limits

[build_drug_vocabulary.py](tools/build_drug_vocabulary.py) queries ChEMBL's
[REST API](https://www.ebi.ac.uk/chembl/api/data/) for drug indications,
molecules/synonyms, and optionally mechanisms and targets. It selects
cancer-related indications using ontology IDs and keyword rules; by default it
requires indication-level development metadata. `--include-all-phases` removes
that metadata requirement, rather than proving that a named export used it.

Names and aliases are cleaned/deduplicated; short ambiguous aliases, biological
terms, common English words and curated excluded drugs are made ineligible for
matching. SQLite retains exclusion reasons and richer indication/mechanism/target
records. TSV exports contain eligible names/aliases, ChEMBL IDs, molecule-level
maximum phase, indication counts and sorted unique indication labels. These
transformations alter selection and representation, not the underlying scientific
evidence. The exact historical options for each committed file are unrecorded.

ChEMBL's licensing FAQ separately cautions about commercial-software-derived
compound-property calculations. The committed six-column TSVs do not contain
those calculated property fields; the generator's SQLite writer does not copy
molecule-property tables. Raw molecule response caches may still contain such
fields. Review component-specific restrictions before distributing caches or
extracting calculated properties for other uses. ChEMBL attribution is not a
blanket grant for unrelated services or all upstream material.

## Other inputs directly associated with vocabulary generation

### EFO identifiers through OLS

The Experimental Factor Ontology (EFO), developed by EMBL-EBI's SPOT team, is
[released under Apache 2.0 subject to EMBL-EBI's Terms of Use](https://ebispot.github.io/efo/about.html#licence).
[Apache 2.0 terms](https://www.apache.org/licenses/LICENSE-2.0) ·
[EMBL-EBI terms](https://www.ebi.ac.uk/about/terms-of-use/).

The builder optionally queries the
[Ontology Lookup Service](https://www.ebi.ac.uk/ols4/ontologies/efo) for descendants
of the EFO neoplasm term (`EFO_0000311`). It uses their identifiers as selection
seeds; it does not copy the OLS ontology hierarchy or definitions into the TSV.
Indication labels in that export come from ChEMBL responses. It also uses fixed
root identifiers and keyword fallback when OLS is skipped or fails. EFO, MeSH
and other identifiers within ChEMBL indication records are not evidence of
additional direct downloads from those ontology providers.

EFO's recommended citation: Malone J, Holloway E, Adamusiak T, Kapushesky M,
Zheng J, Kolesnikov N, Zhukova A, Brazma A, Parkinson H. **Modeling Sample
Variables with an Experimental Factor Ontology.** *Bioinformatics*. 2010;
26(8):1112–1118. DOI: [10.1093/bioinformatics/btq099](https://doi.org/10.1093/bioinformatics/btq099).
The EFO version used historically was not recorded. OLS response caches are
external material, not committed ontology distributions. If redistributing them
or ontology content, retain the applicable license/notices and review imported
terms' provenance; the ChEMBL notice alone is insufficient.

### Word-frequency data and mixed-source SQLite outputs

The builder uses `wordfreq.zipf_frequency(alias, "en")` to filter common words.
**wordfreq — Copyright 2022 Robyn Speer.** Its
[software license](https://raw.githubusercontent.com/rspeer/wordfreq/master/LICENSE.txt)
is Apache 2.0; its data can be redistributed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), with additional
attribution described in the upstream
[NOTICE](https://raw.githubusercontent.com/rspeer/wordfreq/master/NOTICE.md).
The library/data are installed dependencies, not vendored in this repository.

Credit Robyn Speer and the upstream data contributors identified there, including
Google Books Ngram Viewer, the University of Leeds Internet Corpus, Wikipedia,
ParaCrawl, OpenSubtitles, and the SUBTLEX authors led by Marc Brysbaert. SUBTLEX
is freely available data. Retain the upstream notices and the relevant
version's citation/attribution when redistributing frequency-derived material.

The committed TSVs contain no frequency values: wordfreq affects alias selection.
However, generated SQLite stores `english_zipf`, and some exclusion reasons also
contain scores. **Do not label the complete generated SQLite database as solely
CC BY-SA 3.0 or MIT.** Review the combination of ChEMBL and wordfreq-derived
material, attribution and compatible redistribution terms before sharing it.
A separate export omitting frequency-derived values/reasons, or a separately
licensed component arrangement, is a possible future design, not an implemented
change or a determination that every selection-only result has extra obligations.
No universal license for mixed outputs is asserted here.

## Generated datasets and downstream reports

Generated `data/` artifacts are ignored by Git; no ChEMBL SQLite databases or raw
JSON datasets are currently tracked. Local generation is distinct from publishing
or redistributing outputs.

| Artifact | Redistribution consideration |
| --- | --- |
| Vocabulary TSV, substantial reference extracts | Preserve ChEMBL attribution, changes and share-alike licensing; accompany standalone files with these notices and resource provenance |
| Reference SQLite | ChEMBL content plus wordfreq-derived scores/reasons; review combined terms before distribution |
| Raw API/OLS caches | Retain source-specific notices; may contain additional components beyond exported vocabulary columns |
| Deterministic title workbook | Mixes conference metadata with vocabulary-derived names; assess the extent of reproduced reference material and conference rights |
| LLM analysis database/workbook | Includes local ChEMBL matches alongside model results; model generation does not remove source obligations |
| Early-development investigator/scientific intelligence workbook | May reproduce ChEMBL IDs, phase metadata and matches alongside investigator and conference information; review each component and intended distribution |

A report containing an individual therapeutic-agent reference or analytical
finding is not automatically equivalent to redistribution of a substantial
adapted reference database. Conversely, an Excel or model-assisted format does
not automatically exempt copied data. Assess the nature/extent of material,
whether it is a collection or adaptation, applicable rights/exceptions and
intended use; seek targeted licensing review where that classification matters.
Do not apply CC BY-SA to every report indiscriminately or assume blanket exemption.

## Provenance gaps and recommended future manifests

Current outputs do not record a complete build manifest: no ChEMBL release,
retrieval timestamps, generator Git commit, complete options, license/citation,
OLS version or wordfreq version accompanies each TSV/SQLite dataset. SQLite
retains identifiers and some raw scientific metadata, but not a build-level
provenance table. Cache files are response JSON named by a hash of the URL;
file modification times are not reliable retrieval records and reused caches
can mix retrieval periods. See [resource provenance](resources/README.md#committed-vocabulary-provenance).

A future generator could emit `drugs_chembl_cancer.provenance.json` alongside
outputs, with dataset name/checksum, source URLs, upstream releases and release
DOIs, build/retrieval timestamps, generator commit, parameters/blocklist hashes,
dependency/ontology versions, cache-response hashes, licenses, citations and
transformation description. Missing values should be explicit, not guessed.

The ChEMBL FAQ says the API serves the current database; a later metadata query
cannot identify an old cached response's release. The candidate
[status endpoint](https://www.ebi.ac.uk/chembl/api/data/status.json) could be
checked and recorded at build start/end; its live response/fields could not be
verified from this environment during review. A status result alone would still
not establish the release of reused caches. For pinned regeneration, use a named
database dump and its `VERSION` table/release DOI, as described in the
[ChEMBL FAQ](https://chembl.gitbook.io/chembl-interface-documentation/frequently-asked-questions/general-questions#can-you-provide-more-details-on-chembl-releases).
The official download listing is available, but its current release does not
establish the provenance of these files.

No generator, schema, output, resource data or root LICENSE was changed, and no
vocabulary was regenerated for this review. A new build should be versioned as
a new dataset rather than retroactively supplying provenance for the old one.

# MammoTab 2026 reproducibility record

The main analyses use the corrected English archive. Its SHA-256 digest
and that of the archived input are in the [replay report](anc/report.json).
The historical validation and targeted audits concern the earlier precision
archive, identified by its own digest in the manuscript.
The software license covers the code. A public dataset identifier and the
redistribution terms for this particular archive remain unverified.

## Evidence and scope

| ID | Evidence | What it establishes |
| --- | --- | --- |
| E01 | Archive manifest and SHA-256 in the report | English edition, dates, 19 shards, generator 3.0.0, complete namespace setting, no augmentation or local model, recorded repairs and reannotation |
| E02 | JSON, table CSVs, task files and [replay](../mammotab_replay.py) | All 1,716,682 body CSVs and serialized JSONs match. All six uncompressed task digests match. The replay uses the stored CEA and CTA decisions and reuses CPA labels. |
| E03 | [Independent checker](anc/check_tasks.py) | All 79,157,828 positions in the three tasks match their targets. Coordinates, distinct IDs, counts and file digests agree. |
| E04 | [Class counts](anc/cta.tsv), [property counts](anc/cpa.tsv), [analysis](anc/analysis.py) | Corrected-archive coverage, evidence sensitivity and property retention. Each subset uses the same fixed label assignments. |
| E05 | Archived table enwiki-53846-7, original Miami revision 1381884688 cited in Figure 1 | The full five-row table has 25 CEA targets with 21 assignments, four unassigned targets, four assigned classes and six directed properties. Only four columns are shown. Direct class counts in Club, Sport, League and Venue are 0, 1, 5 and 4. |
| E06 | [SemTab exporter](../utilities/semtab.py), [annotation rules](../utilities/wikidata_annotations.py), [index builder](../utilities/wikidata_index.py) and [pipeline](../utilities/dataset_pipeline.py) | Current generation methods and separation between inference and re-export. The manifest records index schema 1. The current builder writes schema 2. |
| E07 | Sources keyed in [references.bib](references.bib) | SemTab tasks, Wikipedia entity linking, MammoTab and LamAPI, related datasets, Wikidata and the scientific writing workflow. The related-work comparison uses annotation units and evidence sources. |
| E08 | Existing author declarations and manuscript title page | Sole author Marco Cremaschi, DISCo, University of Milano-Bicocca. The author reported no funding or competing interests on 3 December 2026. |
| E09 | [Contextual ledger, evidence and type witnesses](../corrections/) | Release-specific decisions at 122 coordinates across 54 tables. The corrected archive keeps each source link for inspection. |
| E10 | [Independent comparison](../mammotab_verify.py) and [hidden-link counts](anc/sensitivity.json) | Replay agreement, all changed records, validation results with and without the pages containing reviewed cells. |
| E11 | Earlier evidence index in `git show 0ff9031:paper/review-notes.md`, entries E10–E17, E20 and E25–E32 | Historical archive identity, title reconciliation, source repairs, automated checks, audit samples, examples, and the inputs for the comparison with other resources. The current supplements cover the corrected archive. |

## What was rerun

The [refinement pass](../mammotab_refine.py) applied the ledger and the
general rules to every input table. It assigned 73 replacement items at
linked positions and 19 at unlinked positions. The remaining 30 reviewed
positions have no item. The 270,466 automatic transfers are counted separately.
Only four CEA targets left the task, all unlinked positions in the Role
column of enwiki-42383313-3 after its only linked item was withdrawn.
The review withheld 28 classes and 11 incident property directions.
Phase checks withheld 368 classes. Role checks excluded 66 P19, 56 P27 and
933 directions for six further properties. All 40,989 changed JSON records
match the independently reconstructed changes. The 1,716,682 body CSVs are
unchanged. The comparison uses a fixed list of expected coordinates for
the six additional property checks.

The page split groups tables by article. Review included 82 cells on
development pages and 40 on validation pages. Of the 640,178 masked
predictions on validation pages, 639,556 are comparisons with an exact,
section-free direct title and all of those agree. Agreement on the other
references is 224 of 622. Excluding the 11 reviewed validation pages
removes 512 matching predictions, leaving all 398 disagreements. Among
52,113 automatic transfers on validation pages, the [sibling check](anc/siblings.json)
finds 9,103 with comparable explicit links under the same heading elsewhere
on the page. The respective counts for unanimous agreement, mixed evidence
and complete disagreement are 9,046, 55 and 2.

These retrospective diagnostics measure agreement with recorded links.
The full dumps, matching SQLite index and repair inputs were unavailable.
The run did not repeat extraction from XML, resolve titles from scratch,
rebuild the class hierarchy or recount property votes. The ledger contains
targeted judgments. A blinded independent review is still required to
estimate semantic accuracy.

The [audit summary](anc/audit.json) records 12,769 groups of identical body
CSVs. A separate direct comparison verified the equality of all 39,778 table
bodies in these groups. After sorting coordinates and labels within tasks,
2,065 groups show at least one difference. A total of 4,402 groups include
both development and validation pages. The two sets overlap in 804 groups.

## Reproduce the results

Run from the repository root with Python 3.10 or later and the packages in
requirements.txt. The recorded run used CPython 3.12.16 on macOS arm64.
Choose unused destinations for the ZIP and result directories. To use
an existing corrected ZIP, skip the refinement command. ZIP timestamps
and compression can vary. Always verify uncompressed file digests and
regenerate the reports together for the exact archive used.

~~~sh
python -m unittest discover -s tests -v
input=work/mammotab_dataset_en_2026-11-01-audited.zip
output=work/mammotab_dataset_en_2026-11-01-corrected.zip
ledger=corrections/enwiki_20261101.tsv
python corrections/check_groups.py "$input"
python mammotab_refine.py "$input" --output "$output" --corrections "$ledger" --workers 5
python mammotab_replay.py "$output" work/replay --workers 5
python mammotab_siblings.py "$output" work/siblings.json
python mammotab_verify.py "$input" "$output" --corrections "$ledger" --out work/checks --report work/replay/report.json --workers 3
python -m utilities.audit_context "$output" work/context.json
python mammotab_audit.py "$output" work/audit --context work/context.json --workers 5
python -m utilities.audit_export work/audit --archive "$output"
python -m paper.anc.analysis --audit work/audit --replay work/replay --siblings work/siblings.json --verification work/checks/verifica.json --output paper/results.tex
python paper/anc/check_tasks.py work/replay
~~~

The analysis command refreshes four JSON files and two TSV files under
paper/anc. To check the numerical inputs from the published aggregates
alone, run the following in the paper directory or extracted package.

~~~sh
python -I anc/analysis.py --output reproduced.tex
cmp results.tex reproduced.tex
~~~

The [full table audit](../README.md#audit-each-table-in-the-english-release)
reconstructs the task streams and checks coordinates, status, type lists,
eligibility and cross-table consistency. It reports review flags separately
from structural failures.

## Engineering checks on 14 December 2026

The same 335 tests ran locally and in the slim Docker image. In each run,
334 passed and the optional GGUF test was skipped. The suite includes
a controlled XML-to-ZIP run, serial and parallel replay,
corruption tests, independent projection of all tasks, sensitivity checks
and exhaustive comparison of ordered pairs on 120 seeded matrices. The
optional GGUF test needs an external model. The release runs without it.

The separate export benchmark samples every thousandth JSON, starting at
zero. On the corrected archive the sample contains 1,717 tables and 163,101
body cells. The three variants rotate in order and each runs one warm-up
plus six measured exports. The two comparison variants use the current
column_repeats counter so that the output schemas agree. All 21 exports
match byte for byte after decompression across 3,441 files per export.
The selected exporter had a median of 0.57137 seconds (46.53% less time
than 7fb91db with the counter added). Concurrent machine load was not
isolated. The timing excludes loading, graph queries and final merging.
It measures export of this sample only.

~~~sh
git show 7fb91db:utilities/semtab.py > work/baseline.py
python -m paper.benchmark_export work/mammotab_dataset_en_2026-11-01-corrected.zip --baseline work/baseline.py
~~~

## Table 3 source audit

The audit covers 37 rows, 16 cited papers and the cited BiodivTab deposit,
plus the release files used to reconcile the counts.

- **Early benchmarks.** Verified Limaye in §6.1 and Figure 5, TableMiner+ in §10.1 and Appendix C, T2Dv2 in §6, Web table stitching in §2 and WikiGS in §5 and Table 1. LimayeAll was rebuilt from refreshed pages. TableMiner+ separately reports 118,927 cells for LimayeAll-Original, the remapping of the original labels. T2Dv2 and Web table stitching report column-to-property matches. [Limaye](https://www.cse.iitb.ac.in/~sunita/papers/vldb2010.pdf), [TableMiner+](https://doi.org/10.3233/SW-160242), [T2Dv2](https://disi.unitn.it/~pavel/OM/articles/Ritze_EDBT17.pdf), [Web table stitching](https://www.vldb.org/pvldb/vol10/p1502-lehmberg.pdf), [WikiGS](https://homepages.tuni.fi/konstantinos.stefanidis/docs/er18/efthymiou.pdf#page=12).
- **SemTab 2019 and 2020.** The 2019 rows use the organizers' Table 2. In the 2019 release, the R1 CTA target file has 121 positions and the ground truth has 120. R2 CEA and CTA target files have 463,773 and 14,561 positions, with 463,796 and 14,780 in ground truth. R3 CTA has 5,762 in both CSVs and 5,752 in print. R3 CPA has 7,561 in the target file and 7,575 in the ground truth and report. For 2020, the audit counts distinct task targets by coordinate from the official ZIP and retains the published means. Round 4 is restricted to the 22,207 generated-table IDs in its CEA ground truth. The combined Round 4 target files also include the 180-table Tough Tables arm. [2019 report](https://pmc.ncbi.nlm.nih.gov/articles/PMC7250611/), [2019 deposit](https://zenodo.org/records/3518539), [2020 report](https://ceur-ws.org/Vol-2775/paper0.pdf#page=2), [2020 deposit](https://zenodo.org/records/4282879).
- **Tough Tables, HardTables and WikidataTables.** Tough Tables uses the article's profile in §4 and Tables 1–2. Its 3,292 unmatched mentions were outside standard CEA scoring. The DBpedia ZIP from the SemTab 2020 deposit has 663,656 CEA and 540 CTA positions and no explicit CEA NIL label. In HardTables 2022 R2, repeated coordinates carry identical records. Removing duplicates subtracts 154/1,598 CEA, 24/256 CTA and 5/35 CPA records from validation/test. The test ZIP has 4,649 table files and a mean of 5.57 rows. The WikidataTables 2023 R1 values come from the distinct validation and test target coordinates in the organizers' challenge package. [Tough Tables paper](https://doi.org/10.1007/978-3-030-62466-8_21), [Tough Tables deposit](https://zenodo.org/records/4246370), [SemTab 2022 report](https://ceur-ws.org/Vol-3320/paper0.pdf#page=4), [HardTables deposit](https://zenodo.org/records/7416036), [SemTab 2023 report](https://ceur-ws.org/Vol-3557/paper0.pdf#page=4), [WikidataTables release](https://github.com/sem-tab-challenge/2023/blob/main/datasets/WikidataTables2023R1.tar.gz).
- **TURL, SOTAB and GitTables.** TURL uses the splits listed in §§5.1 and 6.2–6.4. The three pretraining split sizes also appear in the authors' README and sum to 580,171. The preceding sentence in the paper reports 670,171. The project's processed-data link is unavailable, so these checks use the paper and project documentation. SOTAB v1 uses the large-training, validation and full-test counts in Table 2 and the totals in the release profile. The 46,790 CTA tables in the opening sentence of §4 are the large training split. GitTables 1M and the curated benchmark use §§4.1 and 5.3 and Table 5. Recounting the GitTables 2022 R3 ZIP and three test CSVs confirms 6,892 shared table IDs and 6,228 DBpedia property, 4,411 Schema.org property and 1,000 Schema.org class targets. [TURL paper](https://www.vldb.org/pvldb/vol14/p307-deng.pdf), [TURL project](https://github.com/sunlab-osu/TURL#pretraining), [SOTAB paper](https://ceur-ws.org/Vol-3320/paper1.pdf#page=4), [SOTAB v1 release](https://webdatacommons.org/structureddata/sotab/), [GitTables paper](https://doi.org/10.1145/3588710), [GitTables R3 deposit](https://zenodo.org/records/8124160).
- **REDTab, BiodivTab, Wikary and TSOTSACorpus.** REDTab-standard uses the annotation record counts in §3 and Tables 1–3. The BiodivTab ZIP counts use the union of validation and test and join the released CEA targets to their labels. The Wikidata target and ground-truth CSVs list the row and column in opposite orders. In the DBpedia release, 13 additional cells list NIL as one of several allowed values. The BiodivTab comparison paper's 33,405 labels per graph count the full ground truth. Wikary uses the three final n-ary table counts in Table 4 and the manual review in §2. TSOTSACorpus uses the development corpus sizes from §2. [REDTab](https://aclanthology.org/2022.coling-1.203.pdf), [BiodivTab deposit](https://zenodo.org/records/7319654), [BiodivTab comparison, Table 7](https://ceur-ws.org/Vol-3324/om2022_LTpaper4.pdf#page=10), [Wikary](https://ceur-ws.org/Vol-3320/paper2.pdf), [TSOTSACorpus](https://ceur-ws.org/Vol-3320/paper4.pdf).
- **MammoTab 2026.** The corrected archive aggregates in the final row match the macros regenerated from the bundled evidence.

## arXiv preparation

Run the following command with pdfLaTeX and BibTeX on PATH.

~~~sh
python paper/build.py
~~~

The builder generates a matching main.bbl, compiles the source in isolation,
extracts the ZIP to an empty directory, checks that the aggregate supplement
recreates results.tex and compiles again with shell escape disabled. The PDF
comes from the extracted package. The upload package contains the TeX sources,
the Miami screenshot, the compiled bibliography and the aggregate supplement.
The metadata text is separate. See the [TeX instructions](https://info.arxiv.org/help/submit_tex.html),
[ancillary files](https://info.arxiv.org/help/ancillary_files.html) and
[metadata guide](https://info.arxiv.org/help/prep.html).

The technical check used TeX Live 2026. The author retains responsibility
for scientific review, approval of declarations, choice of distribution
license and subject category, and the final arXiv preview. No submission
or external release was made.

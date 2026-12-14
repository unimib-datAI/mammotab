# MammoTab 2026 reproducibility record

All reported analyses use the corrected English archive. Its SHA-256 digest
and that of the archived input are in the [replay report](anc/report.json).
The software license covers the code. A public dataset identifier and the
redistribution terms for this particular archive remain unverified.

## Evidence and scope

| ID | Evidence | What it establishes |
| --- | --- | --- |
| E01 | Archive manifest and SHA-256 in the report | English edition, dates, 19 shards, generator 3.0.0, complete namespace setting, no augmentation or local model, recorded repairs and reannotation |
| E02 | JSON, table CSVs, task files and [replay](../mammotab_replay.py) | All 1,716,682 body CSVs and serialized JSONs match. All six uncompressed task digests match. The replay uses the stored CEA and CTA decisions and reuses CPA labels. |
| E03 | [Independent checker](anc/check_tasks.py) | All 79,157,828 positions in the three tasks match their targets. Coordinates, distinct IDs, counts and file digests agree. |
| E04 | [Class counts](anc/cta.tsv), [property counts](anc/cpa.tsv), [analysis](anc/analysis.py) | Results in Tables 2 to 4, Figure 2 and the text. Each subset uses the same fixed label assignments. |
| E05 | Archived table enwiki-53846-7, original Miami revision 1381884688 cited in Figure 1 | The full five-row table has 25 CEA targets with 21 assignments, four unassigned targets, four assigned classes and six directed properties. Only four columns are shown. Direct class counts in Club, Sport, League and Venue are 0, 1, 5 and 4. |
| E06 | [SemTab exporter](../utilities/semtab.py), [annotation rules](../utilities/wikidata_annotations.py), [index builder](../utilities/wikidata_index.py) and [pipeline](../utilities/dataset_pipeline.py) | Current generation methods and separation between inference and re-export. The manifest records index schema 1. The current builder writes schema 2. |
| E07 | Sources keyed in [references.bib](references.bib) | SemTab tasks, Wikipedia entity linking, MammoTab and LamAPI, related datasets, Wikidata and the scientific writing workflow. The related-work comparison uses annotation units and evidence sources. |
| E08 | Existing author declarations and manuscript title page | Sole author Marco Cremaschi, DISCo, University of Milano-Bicocca. The author reported no funding or competing interests on 3 December 2026. |
| E09 | [Contextual ledger, evidence and type witnesses](../corrections/) | Release-specific decisions at 122 coordinates across 54 tables. The corrected archive keeps each source link for inspection. |
| E10 | [Independent comparison](../mammotab_verify.py) and [hidden-link counts](anc/sensitivity.json) | Replay agreement, all changed records, validation results with and without the pages containing reviewed cells. |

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

## arXiv preparation

Run the following command with pdfLaTeX and BibTeX on PATH.

~~~sh
python paper/build.py
~~~

The builder generates a matching main.bbl, compiles the source in isolation,
extracts the ZIP to an empty directory, checks that the aggregate supplement
recreates results.tex and compiles again with shell escape disabled. The PDF
comes from the extracted package. The upload package contains only the TeX
sources, compiled bibliography and aggregate supplement. The metadata text
is separate. See the [TeX instructions](https://info.arxiv.org/help/submit_tex.html),
[ancillary files](https://info.arxiv.org/help/ancillary_files.html) and
[metadata guide](https://info.arxiv.org/help/prep.html).

The technical check used TeX Live 2026. The author retains responsibility
for scientific review, approval of declarations, choice of distribution
license and subject category, and the final arXiv preview. No submission
or external release was made.

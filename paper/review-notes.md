# MammoTab 2026 reproducibility record

## Scientific review of 16 December 2026

The [manuscript](main.tex) describes the corrected deterministic English
archive. The [release record](anc/release.json) and [full replay](anc/report.json)
identify the same 5,931,732,800-byte file.

~~~
mammotab_dataset_en_2026-11-01-quality-rules-corrected.zip
87c47f8a278aa3ff2f75024b81087f341bd21ef954617bc9b65bd94d56ed35b6
~~~

The generator used no language model. AI-assisted review informed certain
corrections. A subsequent diagnostic review left the exported labels intact.
The evidence supports claims about coverage, reproducibility and sensitivity
to the choice of evidence. A population estimate of semantic accuracy or a
claim of higher accuracy than Qwen would require independent human judgments.

### Release and validation

| Check | Result |
| --- | --- |
| [Inputs and selection](anc/release.json) | Nineteen English Wikipedia shards of 1 November 2026 and Wikidata of 23 November 2026 produced 1,717,199 candidate tables. The corrected archive retains 1,640,075 and excludes 77,124. |
| [Correction ledger](anc/refinements.tsv) | The initial 122 cell decisions in 54 tables precede automatic transfers. A later pass affected 753 tables, including 588 header corrections, 53 repaired texts and two exclusions. It withdrew four classes and 242 directed properties. Categories overlap. |
| [Archive replay](prepare_replay.py) and [task checker](anc/check_tasks.py) | The replay reproduced all 3,280,150 table CSV and JSON files and all six task digests. The coordinate check covered 76,635,607 positions and verified all 230 column-rule assignments against the archived matrices. |
| [Structural audit](anc/audit.json) | 1,496,619 tables passed without a flag, 131,420 had review findings only and 12,036 had warnings. Of 12,363 groups of identical CSV bodies, 4,271 cross the page split and 1,992 differ on a task. These groups can overlap. |
| [Transfer replay](prepare_masks.py) | The rule honored both rounds of abstentions. The sensitivity exclusion used the 11 validation pages in the initial ledger. The repeated full analysis gave identical class, property, masking, sibling and audit results. |
| [Extraction order](anc/release.json) | A new XML extraction agreed structurally for 564 of 580 year and party tables. Removing year separators before filtering dropped 18 columns with 33 item assignments in the other 16 tables. The release preserves the checkpoint coordinates. |

### Comparison with corrections held fixed

| Condition | Tables | CEA targets | CEA items | CTA assignments | CPA directions |
| --- | ---: | ---: | ---: | ---: | ---: |
| No proposal, projected | 1,640,073 | 67,554,067 | 43,244,232 | 1,903,842 | 524,932 |
| Recorded Qwen veto, projected | 1,640,075 | 67,554,092 | 43,244,449 | 1,903,852 | 524,932 |
| Deterministic reference | 1,640,075 | 67,554,092 | 43,244,466 | 1,903,853 | 524,932 |

The [request ledger](anc/context.tsv) covers 1,178 decisions on 987 tables,
disjoint from the final corrections. Two request tables failed admission.
All 230 assignments on the retained tables involve 23 items on 131 pages.
Of the 234 additional item assignments over the no-proposal condition,
228 concern shared tables and six come from two newly admitted tables.
The latter include four pre-existing assignments.

[Reversal from the corrected archive](anc/baseline.py) and forward
application of the final changes to the historical comparison ZIPs
agreed on all 12 task digests and row counts. The model comparison
reuses recorded decisions. The [213 masked reviews](anc/review.tsv)
and [17 visible reviews](anc/veto.tsv) used different protocols.

### Semantic review after correction

The [sample](anc/semantic_sample.tsv) covers 380 positions in 377 tables
on 375 pages after excluding 1,082 pages. The 200 transfers occupy
195 pages. Three other groups cover 60 direct links, 60 assigned classes
and 60 directed properties. The AI-assisted review classified 351 as
compatible, 11 as incompatible and 17 as uncertain. D026 received only a
file check. The four sampling designs preclude a pooled accuracy claim.
The [200-page draw for human review](anc/sample.json) is a separate sample.

All [301 flagged directions](anc/semantic_roles.tsv) met the graph majority
criterion. The role assessment found 46 incompatible, 193 uninformative,
56 ambiguous and six defensible. Two sports cases depend on the precise
criterion. The [targeted cell search](anc/semantic_cells.tsv) found 86
identity mismatches and 125 manufacturer cases conditional on distinguishing
company from brand. These 211 coordinates include the three sampled cell
incompatibilities. They occupy only 35 pages. The [correction checks](anc/semantic_checks.tsv)
track the 28 replacements, 33 abstentions and four cells in excluded
tables separately from the 12 remaining namesake errors.

### Which evidence does the resolver use?

[Context replay](anc/context.py) recovered the original decisions from
the preannotation inputs and frozen index. Reversing the candidates, the
selected examples or both made no difference in 4,712 decisions counting
the original order. With the last four eligible cells in place of the first
four, the set of example items changed in 1,007 requests. Ten assignments
were lost and two gained. These tests distinguish order within a fixed
set from choosing the set itself.

Removing the examples gave 101 answers, with 132 losses and three gains.
Two tables left the export, including four pre-existing item assignments.
The net loss was 133 items and seven classes. Without heading and caption
there were 180 answers, 50 fewer items and three fewer classes. None of
the changes replaced one assigned item with another. The experiments
keep type scores and earlier selection fixed. They do not measure the
effect of deleting context from the entire pipeline.

The results are clustered by referent. Novikov and the IUCN category
Critically Endangered account for 128 of the 230 assignments. The latter
accounts for 45 of 50 losses without heading and caption. Novikov
accounts for 55 of 132 losses without examples. The Driver example in
enwiki-37874858-3 illustrates an abstention when the example items and
the proposed item record the same occupation but different sports.

### What can the comparisons establish?

| Question | Finding and remaining limit | Evidence |
| --- | --- | --- |
| How informative is the masked score? | The rule answered 628,585 of 1,804,879 eligible cells. Of those predictions 628,196 matched the hidden item. Every answer also matched lookup of the display text, as expected from the donor constraint. Of 711,141 additional answers from lookup, 193,034 matched. Both page partitions informed development. | [Masked links](anc/sensitivity.json), [lookup](anc/transfers.json) |
| What evidence remains for actual transfers? | Of 50,612 recipients on validation pages, 1,778 lack a usable heading. Just 62 have a same-heading counterpart on another table of the page after removing canonical links. They occur on nine pages. A single page accounts for 47 of 57 disagreements. | [Sibling tables](anc/siblings.json), [decomposition](anc/transfers.json) |
| Does Qwen improve accuracy? | The retained and rejected decisions cover exactly the same proposals as the deterministic run. The 17 rejections concern only three people. A review with proposals visible found 16 direct and one contextual match. Neither superiority nor equivalence in accuracy follows. | [Projection](anc/proposals.py), [sources](anc/veto.tsv) |
| Were the proposal checks independent? | Of the 230 selected positions, 72 had already received targeted scrutiny. All 72 were in the 213 cases reviewed with the generator decision hidden. Earlier reviews are reused as documentary evidence. | [Coordinates](anc/proposals.json), [review](anc/review.tsv) |
| Is the model stable? | Reversing examples changed 14 of 230 decisions across two sequential passes. A repeated reversed prompt produced both outcomes. With one model instance per call, seven of 167 pairs differed. Two original outcomes differed between protocols. Execution conditions prevent a purely causal interpretation of order. | [Sequential run](anc/order.tsv), [fresh instances](anc/fresh.tsv) |
| Can lower volume explain the vocabulary loss? | The class and property filters remove 1,198 classes and 71 properties. Assignment sampling gives expectations of 495.89 and 25.71. Sampling whole pages gives 549.25 and 30.66, matching the retained volume in expectation. These are descriptive controls without a significance claim. | [Page counts](anc/pages.json), [calculations](anc/analysis.py) |
| Do filters guarantee correct meaning? | The 894 flags include 115 property assignments with full eligibility and unanimous votes. Removing all flags leaves both vocabulary counts unchanged at each focal threshold. Inspection flags cannot serve as error labels. | [Role records](anc/residual.tsv), [audit](anc/residual.py) |

## Reproduction

The initial build took 20 h 36 min 44 s from empty storage to the first
checkpoint. Selection through export of the column-rule checkpoint took
8 min 38 s, including 6 min 9 s for export, graph checks and checksum.
The final correction pass took 222.94 s with five workers and the separate
integrity check took 107.62 s. No continuous measurement covers all stages
and the intervening quality work.

The [supplement](anc/README.txt) reproduces the four numerical TeX files
using the Python standard library. The recorded judgments are inputs to
the calculation. Repeating the archive generation, graph checks and model
experiment needs external files. The release record identifies both source
packages and the historical comparison. The public repository alone cannot
reconstruct the generation. The [Qwen packaging helper](prepare_kit.py)
applies only to the historical control.

With the original work directory and Python 3.12 environment, follow the
instructions in [prepare_replay.py](prepare_replay.py) for the full archive
replay, then run these commands from the project root.

~~~sh
python3 paper/anc/release.py --collect work --output paper/release.tex
python3 -IB paper/anc/context.py --replay "$PWD"
python3 -IB paper/anc/proposals.py --replay "$PWD"
python3 -IB paper/anc/experiments.py --output paper/experiments.tex
python3 -IB paper/anc/semantic.py --output paper/semantic.tex
~~~

The corrected generator passed 325 project tests and 480 snapshot tests.
These suites overlap. Each skipped the optional real-model test. The 31
correction tests passed in both copies. Normalizing the four accepted
alternative identifiers across 67,554,092 CEA rows reproduced the
canonical digest.

### Bibliographic checks

The 28 distinct keys in the LaTeX citation stream match the BibTeX database
and compiled bibliography. In the first pass, Crossref supplied metadata
for ten DOIs and DataCite for five. The added [TabEL chapter](https://doi.org/10.1007/978-3-319-25007-6_25)
uses the authors, volume and pages in the [institutional record](https://murex.mahidol.ac.th/en/publications/tabel-entity-linking-in-web-tables/).
Sections 5.2 and 5.3 distinguish full link removal from a test with other
links visible. No score was imported into the MammoTab evaluation. The other
records point to ten CEUR papers, an ACL paper and the model repository. The citation validator was given the actual
LaTeX citation stream. Scanning the raw preamble as Markdown would treat
three TeX control sequences as citations and miss a table-specific citation.

| Record | Editorial decision and evidence |
| --- | --- |
| MammoTab 22 | Attribute the Wikidata dates separately. The [paper, §3](https://ceur-ws.org/Vol-3320/paper3.pdf#page=3) gives 20 May 2022 and the [deposit](https://doi.org/10.5281/zenodo.7014472) gives 8 July. |
| MammoTab 25 | Keep separate entries for the [ISWC chapter](https://link.springer.com/chapter/10.1007/978-3-032-09530-5_8) and the [Zenodo data](https://doi.org/10.5281/zenodo.16562700). The identical titles triggered a duplicate alert. The chapter uses the 2026 imprint, after online publication in October 2025. |
| SemTab 2025 | The [organizers' report, §2.1](https://ceur-ws.org/Vol-4144/om2025-SemTab-paper0.pdf#page=2) attributes 84,907 annotations to Round 1. |
| TURL | Retain 2021 as printed in the [PVLDB reference format](https://www.vldb.org/pvldb/vol14/p307-deng.pdf#page=1). Crossref records publication in November 2020. |
| T2Dv2 | Match the title punctuation and include the [EDBT paper](https://openproceedings.org/2017/conf/edbt/paper-148.pdf). The DOI registry's resource type does not describe the conference publication. |
| REDTab | Use the title, publisher and location from [ACL Anthology](https://aclanthology.org/2022.coling-1.203/). |
| Online resources | Link the [model revision](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) and the [unversioned Scientific Agent Skills record](https://arxiv.org/abs/2609.00065). The latter listed v2 at review time. |

## Table 3 source audit

The audit covers 37 rows, 16 cited papers and the cited BiodivTab deposit,
plus the release files used to reconcile the counts.

- **Early benchmarks.** Verified Limaye in §6.1 and Figure 5, TableMiner+ in §10.1 and Appendix C, T2Dv2 in §6, Web table stitching in §2 and WikiGS in §5 and Table 1. LimayeAll was rebuilt from refreshed pages. TableMiner+ separately reports 118,927 cells for LimayeAll-Original, the remapping of the original labels. T2Dv2 and Web table stitching report column-to-property matches. [Limaye](https://www.cse.iitb.ac.in/~sunita/papers/vldb2010.pdf), [TableMiner+](https://doi.org/10.3233/SW-160242), [T2Dv2](https://disi.unitn.it/~pavel/OM/articles/Ritze_EDBT17.pdf), [Web table stitching](https://www.vldb.org/pvldb/vol10/p1502-lehmberg.pdf), [WikiGS](https://homepages.tuni.fi/konstantinos.stefanidis/docs/er18/efthymiou.pdf#page=12).
- **SemTab 2019 and 2020.** The 2019 rows use the organizers' Table 2. In the 2019 release, the R1 CTA target file has 121 positions and the ground truth has 120. R2 CEA and CTA target files have 463,773 and 14,561 positions, with 463,796 and 14,780 in ground truth. R3 CTA has 5,762 in both CSVs and 5,752 in print. R3 CPA has 7,561 in the target file and 7,575 in the ground truth and report. For 2020, the audit counts distinct task targets by coordinate from the official ZIP and retains the published means. Round 4 is restricted to the 22,207 generated-table IDs in its CEA ground truth. The combined Round 4 target files also include the 180-table Tough Tables arm. [2019 report](https://pmc.ncbi.nlm.nih.gov/articles/PMC7250611/), [2019 deposit](https://zenodo.org/records/3518539), [2020 report](https://ceur-ws.org/Vol-2775/paper0.pdf#page=2), [2020 deposit](https://zenodo.org/records/4282879).
- **Tough Tables, HardTables and WikidataTables.** Tough Tables uses the article's profile in §4 and Tables 1–2. Its 3,292 unmatched mentions were outside standard CEA scoring. The DBpedia ZIP from the SemTab 2020 deposit has 663,656 CEA and 540 CTA positions and no explicit CEA NIL label. In HardTables 2022 R2, repeated coordinates carry identical records. Removing duplicates subtracts 154/1,598 CEA, 24/256 CTA and 5/35 CPA records from validation/test. The test ZIP has 4,649 table files and a mean of 5.57 rows. The WikidataTables 2023 R1 values come from the distinct validation and test target coordinates in the organizers' challenge package. [Tough Tables paper](https://doi.org/10.1007/978-3-030-62466-8_21), [Tough Tables deposit](https://zenodo.org/records/4246370), [SemTab 2022 report](https://ceur-ws.org/Vol-3320/paper0.pdf#page=4), [HardTables deposit](https://zenodo.org/records/7416036), [SemTab 2023 report](https://ceur-ws.org/Vol-3557/paper0.pdf#page=4), [WikidataTables release](https://github.com/sem-tab-challenge/2023/blob/main/datasets/WikidataTables2023R1.tar.gz).
- **TURL, SOTAB and GitTables.** TURL uses the splits listed in §§5.1 and 6.2–6.4. The three pretraining split sizes also appear in the authors' README and sum to 580,171. The preceding sentence in the paper reports 670,171. The project's processed-data link is unavailable, so these checks use the paper and project documentation. SOTAB v1 uses the large-training, validation and full-test counts in Table 2 and the totals in the release profile. The 46,790 CTA tables in the opening sentence of §4 are the large training split. GitTables 1M and the curated benchmark use §§4.1 and 5.3 and Table 5. Recounting the GitTables 2022 R3 ZIP and three test CSVs confirms 6,892 shared table IDs and 6,228 DBpedia property, 4,411 Schema.org property and 1,000 Schema.org class targets. [TURL paper](https://www.vldb.org/pvldb/vol14/p307-deng.pdf), [TURL project](https://github.com/sunlab-osu/TURL#pretraining), [SOTAB paper](https://ceur-ws.org/Vol-3320/paper1.pdf#page=4), [SOTAB v1 release](https://webdatacommons.org/structureddata/sotab/), [GitTables paper](https://doi.org/10.1145/3588710), [GitTables R3 deposit](https://zenodo.org/records/8124160).
- **REDTab, BiodivTab, Wikary and TSOTSACorpus.** REDTab-standard uses the annotation record counts in §3 and Tables 1–3. The BiodivTab ZIP counts use the union of validation and test and join the released CEA targets to their labels. The Wikidata target and ground-truth CSVs list the row and column in opposite orders. In the DBpedia release, 13 additional cells list NIL as one of several allowed values. The BiodivTab comparison paper's 33,405 labels per graph count the full ground truth. Wikary uses the three final n-ary table counts in Table 4 and the manual review in §2. TSOTSACorpus uses the development corpus sizes from §2. [REDTab](https://aclanthology.org/2022.coling-1.203.pdf), [BiodivTab deposit](https://zenodo.org/records/7319654), [BiodivTab comparison, Table 7](https://ceur-ws.org/Vol-3324/om2022_LTpaper4.pdf#page=10), [Wikary](https://ceur-ws.org/Vol-3320/paper2.pdf), [TSOTSACorpus](https://ceur-ws.org/Vol-3320/paper4.pdf).
- **MammoTab 2026.** The final archive aggregates in the final row match the macros regenerated from the bundled evidence.

## arXiv preparation

Run the following command with pdfLaTeX and BibTeX on PATH.

~~~sh
python3 paper/build.py
~~~

The builder compiles the manuscript in isolation and generates main.bbl.
It extracts the arXiv ZIP into an empty directory, verifies all four generated
TeX inputs against the supplement, compiles again with shell escape disabled
and writes identical copies of the resulting PDF. The metadata is separate.
The option --sources-only checks and packages the sources without replacing
the PDFs. See the [TeX instructions](https://info.arxiv.org/help/submit_tex.html),
[ancillary files](https://info.arxiv.org/help/ancillary_files.html) and
[metadata guide](https://info.arxiv.org/help/prep.html).

The author should confirm the declarations, distribution license, subject
category and arXiv preview before submission. The data archive has no
confirmed public identifier or redistribution terms. The repository
license applies to software. The arXiv bundle excludes the full archive,
generator kits, model weights and local review materials beyond the
published supplement.

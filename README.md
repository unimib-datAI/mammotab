<div align="center">
  <h1 align="center">
    MammoTab
    <br />
    <br />
    <a href="https://unimib-datai.github.io/mammotab-docs/">Technical Documentation</a>
  </h1>
</div>

## MammoTab 3

MammoTab builds a SemTab dataset from local Wikipedia and Wikidata snapshots. The local
SQLite index provides Wikipedia title mapping, labels, aliases, P31 types, P279 class
relationships, and directed Wikidata predicates. The pipeline uses these facts directly
for CEA, CTA, and CPA. It runs offline once the input files and Python dependencies
are available.

### Run in Docker

The English pipeline uses deterministic rules by default. The `slim` image
contains everything it needs, including the disambiguation rules. Build it
from the repository root. Store the downloaded snapshots under `dumps/` and create
`work/` for the index and datasets. The snapshots are mounted read-only and the
results are written with your host user ID.

```sh
docker build --target slim -t mammotab:3.0.0 .
mkdir -p work

docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$PWD/dumps,dst=/dumps,readonly" \
  --mount "type=bind,src=$PWD/work,dst=/work" \
  mammotab:3.0.0 index /dumps/wikidata-all.json.bz2 /work/wikidata.sqlite \
  --wiki enwiki --wiki itwiki

docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$PWD/dumps,dst=/dumps,readonly" \
  --mount "type=bind,src=$PWD/work,dst=/work" \
  mammotab:3.0.0 run --index /work/wikidata.sqlite --wiki enwiki \
  --output /work/mammotab_dataset_en /dumps/enwiki-pages-articles.xml.bz2
```

To reproduce the optional model check, build with
`docker build --target full -t mammotab:3.0.0-gguf .` and use that image instead.
Mount the directory containing your model with
`--mount "type=bind,src=$PWD/models,dst=/models,readonly"` before the image name
and add `--llm-model /models/your-model.gguf` to the `run` arguments.

The standalone commands use the same mounted working directory. Call them with
`--entrypoint python` and an absolute script path such as
`/app/mammotab_annotate.py`. Use `--entrypoint bash` for the parallel launchers.
Run the integration tests in the image with
`docker run --rm --network none --entrypoint python mammotab:3.0.0 -m unittest discover -s /app/tests -v`.
To include the GGUF test, use the full image, mount the model and set
`-e MAMMOTAB_TEST_MODEL=/models/your-model.gguf` before the image name.

### Build a dataset

Use Python 3.10 or later. Download a [Wikidata JSON snapshot](https://www.wikidata.org/wiki/Wikidata:Database_download)
and the [Wikimedia current content export](https://dumps.wikimedia.org/other/mediawiki_content_current/)
for the Wikipedia edition you want to process. Choose the most recent date with a published
`xml/bzip2/SHA256SUMS` and verify all shards against that file. The CLI accepts
uncompressed files, gzip, and bzip2. Wikidata JSON files should use the dump format with one entity object per line.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python mammotab.py index wikidata-all.json.bz2 wikidata.sqlite --wiki enwiki --wiki itwiki
python mammotab.py run --index wikidata.sqlite --wiki enwiki --output mammotab_dataset_en \
  enwiki-pages-articles.xml.bz2
```

Build the index once for the editions you plan to use. Run the pipeline separately
for each Wikipedia edition. Pass all article shards for an edition in the same run
to resolve redirects that cross shard boundaries. Use complete XML files or the XML
shards published by Wikimedia. The pipeline checks the declared edition in each
dump's XML header against `--wiki` when the header identifies an edition.
Add `--complete-wiki` only when the inputs cover the edition's article namespace.
A missing unprefixed target in a complete
snapshot becomes `NIL`. An existing page without a supported Wikidata match, a
missing prefixed target, or an unverified target in a partial snapshot stays
unresolved and is exported as `UNKNOWN` when targeted.
Conflicting snapshot titles, redirect cycles, and redirects to missing pages in a
complete snapshot also stay unresolved.
An existing redirect can retain its own Wikidata item when Wikidata marks the
sitelink as intentional, or the redirect title matches the label or an alias of
its uniquely indexed item. New indexes record intentional redirect badges.
For a link to a section, a unique item from a redirect to that exact section
can identify the visible mention. A link to a catalog or disambiguation page
keeps that item only when the cell explicitly refers to the page itself.
An anchor within the source article needs the same section-specific evidence.
For an apparently absent link target, MediaWiki comments and direction marks
are checked before labeling it NIL. A repaired link needs corroboration from
the displayed name or a verified section before it receives a Wikidata item.
In English rugby league tables, a Position cell can also identify a specific
role when its label agrees with the linked section and Wikidata has
one matching rugby league position. Its resolution status is `section_role`.
With `--complete-wiki`, `--wikipedia-title-conflicts FILE` accepts a UTF-8 list
with one title per line. Use it for titles whose absence from the XML conflicts
with independent evidence about the snapshot. Their CEA targets receive
`UNKNOWN`. The export manifest records the file name and its SHA-256 checksum.

**Quality checks for the November 2026 English edition**

Use `run --complete-wiki --quality-en-2026` with the full 1 November enwiki
XML input, the 23 November Wikidata index and no augmentations. This profile
checks three documented structural exceptions against their source layouts,
loads the two [title conflict lists](corrections/title_conflicts.md) and
preserves uncertainty for disputed titles. An extra
`--wikipedia-title-conflicts FILE` extends the bundled lists.

After annotation, at least one body column must have `--min-links` Wikidata
item assignments (default 3). Repeated items count. Headers, NIL and UNKNOWN
do not count. The profile also excludes tables with remaining double braces
or double square brackets, nested table markup or layout attributes in the
text, headers or caption. The export manifest records the selection counts and the digest of the title set.
The historical review ledger is a separate release step. The flag alone
does not reproduce manual decisions from previous releases.

The index contains direct item-valued claims at the best Wikidata rank for each
subject and property. Build a new index at a new path when refreshing a snapshot.
Use separate output directories for different runs. Full dumps and their indexes
require substantial disk space. MammoTab reads the Wikipedia dump twice, once for
the title and redirect catalog and once for extraction. Both the index build and
the combined export publish their output only after completion. The CLI reports
progress on stderr during indexing, cataloging, and extraction.
Pass `--zip --output dataset.zip` to store the same dataset files in a compressed archive.

### Output and options

- `tables/` holds the CSV tables, and `json/` holds their metadata, aligned
  matrices, and link resolution status. CEA and CPA use zero-based body coordinates.
  When an English table groups rows by year, `section_years` stores the year of
  each body row and `section_year_links` records available links by year.
  A mixed layout can supply a list of headings for an individual row in
  `row_header_overrides`. Look up the zero-based body row as a string and use
  the last general header row when the key is absent.
- `gt/` and `target/` hold the CEA, CTA, and CPA CSV files. CEA and CTA use Wikidata
  item IRIs. CEA keeps retained cells with unresolved links as `UNKNOWN`.
  In English `Country of origin` columns, an unlinked cell can receive a CEA
  when its text matches a canonical Wikipedia title with exactly one Wikidata item
  and that item is the only indexed `P495` value of the row's single linked subject.
  In a single-season league table, an exact stadium or city name can receive a
  CEA when the relevant `P115` or `P131` statement agrees and an explicit link for
  another club in the same column corroborates the exact name. Other links with
  that label must also agree. The link stays empty, and the JSON marks the cell
  as `row_p495`, `row_p115` or `row_p131`. `entities_inferred` counts these cells
  separately from resolved links.
  In an English `Industry` column, a link to a discipline or a resource can be
  disambiguated to an industry when one `P452` claim on the linked company matches
  the displayed name. These links have status `row_p452` and are counted in
  `industry_disambiguations`. CPA uses independently resolved entity pairs.
  For [reviewed namesakes](corrections/identity_review.md), a replacement must
  match the source page, the column role and additional evidence in the row.
  The archive replay also checks conflicting birth years or fathers before
  retaining a name transferred from another row.
  CTA prefers directly attested classes that meet the column coverage threshold and
  considers ancestors up to three Wikidata subclass steps away. A uniquely more
  specific class can refine the result when it preserves every supporting cell.
  Published CTA labels and candidates must exist in the indexed Wikidata snapshot.
  The cell JSON preserves the original P31 evidence, including references to missing
  classes. A column with insufficient support for an existing class receives `UNKNOWN`.
  When a column repeats entities and has at least three distinct linked items,
  a candidate type also needs support from at least half of those items.
  In an English `Actor` or `Actors` column, Wikidata occupations can refine a
  generic human type when the row coverage threshold is met and at least 95%
  of the distinct items support `actor`. The JSON records `P106` in `col_type_basis`.
  In a `Language` column alongside linked films, exact natural-language names
  and film-language statements can establish the column type. Its evidence is `P364`.
  In a literal `Year` column, links to named annual editions do not supply
  event types when the displayed years consistently serve as link labels.
  For an otherwise unclassified sparse column, the populated cells can establish a type when at
  least three distinct linked entities match their visible names or aliases.
  CPA reports a directed property such as `P17` when a unique property has support from a
  majority of distinct linked entity pairs and at least two such pairs. CPA coordinates give
  the subject column first and the object column second. Both directions are evaluated.
  For English tables, explicit column roles can rule out a property despite its
  support in Wikidata. Examples include birthplace in a constituency column and
  diplomatic relations inferred from opposing teams in a sports table.
  In a team roster with a city and venue column, ownership requires a compatible
  role. Between two `Country` columns, a `P17` annotation requires support from
  at least one pair of distinct items.
  In a person's results table, a column of final opponents with documented wins
  and losses does not receive a winner property for the whole column.
- `mammostats_semtab.json` reports metrics for the exported tables. Its row and cell
  counts exclude headers. `manifest.json` records input names, edition, configuration,
  and seed.
- `--augment aliases=70` changes the text of eligible entity cells using aliases from
  the indexed language. Other modes are `acronyms`, `typos`, and `numbers`. Acronyms
  use the bundled English list. You can repeat `--augment MODE=PERCENT` and set
  `--seed` for repeatable changes. The statistics count actual changed cells.

### Deterministic disambiguation and optional GGUF check

Direct Wikidata links and unambiguous Wikipedia matches take precedence. For
ambiguous matches, MammoTab first checks type agreement against the other linked
cells in the column. NIL and lookups without candidates stay outside this step.

For `mammotab.py run --wiki enwiki`, the default resolver considers remaining
mentions with 2 to 12 candidates. It requires evidence for a single candidate.
It checks the heading and caption against Wikidata descriptions, and uses sports
and occupations shared by a strict majority of at least two distinct linked
examples in the column. An occupation on its own must also match both the
candidate description and the descriptions of a majority of distinct examples.
The resolver checks the mention against indexed names and
aliases. Ties, conflicting evidence and unsupported proposals stay unresolved.

The default run needs only `requirements.txt`. Its manifest records
`column_evidence_policy` as `column-evidence-v2` and `llm_model` as `null`.
`column_evidence_attempts` counts mentions evaluated, including abstentions.
`column_evidence_links` counts assignments with status `column_evidence`.
The model counters stay at zero.

Use `--no-proposals` to disable this step for a baseline comparison. Other
Wikipedia editions keep it disabled by default. Alternatively, `--llm-model`
requires an explicit YES from a local GGUF model for each proposal. The model
can reject a proposal but cannot select another candidate. In this mode
`llm_attempts` counts mentions submitted to the resolver, including those
discarded before inference, and `llm_links` counts confirmed assignments.
Neither mode lets these assignments contribute votes to CPA.

For the English quality release built from the 2026-11-01 Wikipedia and
2026-11-23 Wikidata snapshots, `manifest.json` lists reviewed CEA alternatives
in `cea_equivalences` when the relevant assignments are present in either mode.
Four cells for Lily Crosthwaite retain `Q105718143` as the single reference.
The [Soccerdonna profile](https://www.soccerdonna.de/en/crosthwaite/profil/spieler_51567.html)
and [league profile](https://www.wslfootball.com/players/lily-crosthwaite)
match the name and birth date on `Q141872481`. This second identifier is
accepted only at the four listed body coordinates. To apply the policy,
normalize the four-column CEA submission before ordinary exact scoring.
Use the manifest from the release being scored and a new output file.

```sh
python utilities/cea_equivalences.py manifest.json predictions.csv normalized.csv
```

The normalizer preserves row count, order and the input notation (QID or
Wikidata entity IRI). A generic scorer reading only the reference CSV
cannot see these alternatives. CTA and CPA use the original identifiers.

```sh
python -m pip install -r requirements-llm.txt
python mammotab.py run --index wikidata.sqlite --wiki enwiki --output mammotab_dataset_llm \
  --llm-model /path/to/local-model.gguf enwiki-pages-articles.xml.bz2
```

`llama-cpp-python` may require a compiler and CMake to install. Inference reads
only the local model and index at runtime.

### Standalone stages

`mammotab_extract.py` extracts Wikipedia tables and `mammotab_annotate.py` annotates
filtered tables. Existing commands using `mammotab_v3.py` or
`mammotab_wikidata.py` can keep those entry points.
Use `--index` or `MAMMOTAB_INDEX` for stages that read Wikidata.
The standalone annotation command accepts `--wikipedia-dump` repeatedly
when it needs redirect handling or complete-corpus NIL classification. Run
`python mammotab.py run --help` for the combined workflow and stage-specific
`--help` for individual commands.
The combined English Wikipedia workflow resolves `flag` aliases from the Country
data templates in the XML. For standalone extraction, supply those XML shards
with `mammotab_extract.py --country-data-dump` when they are available.

Run the integration tests with `python -m unittest discover -s tests -v`.
Set `MAMMOTAB_TEST_MODEL` to a local GGUF to include the optional model check.

## License

The MammoTab tool is [AGPL](./LICENSE) licensed.

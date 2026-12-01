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

The default image includes the CPU runtime for local GGUF models. Build it from
the repository root. Store the downloaded snapshots under `dumps/` and create
`work/` for the index and datasets. The snapshots are mounted read-only and the
results are written with your host user ID.

```sh
docker build -t mammotab:3.0.0 .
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

For local disambiguation, mount the directory containing your model with
`--mount "type=bind,src=$PWD/models,dst=/models,readonly"` before the image name
and add `--llm-model /models/your-model.gguf` to the `run` arguments.
Build a smaller image for the standard pipeline with
`docker build --target slim -t mammotab:3.0.0-slim .`.

The standalone commands use the same mounted working directory. Call them with
`--entrypoint python` and an absolute script path such as
`/app/mammotab_annotate.py`. Use `--entrypoint bash` for the parallel launchers.
Run the integration tests in the image with
`docker run --rm --network none --entrypoint python mammotab:3.0.0 -m unittest discover -s /app/tests -v`.
To include the GGUF test, mount the model and set
`-e MAMMOTAB_TEST_MODEL=/models/your-model.gguf` before the image name.

### Build a dataset

Use Python 3.10 or later. Download a [Wikidata JSON snapshot](https://www.wikidata.org/wiki/Wikidata:Database_download)
and the matching [Wikipedia article XML dumps](https://dumps.wikimedia.org/) for the
edition you want to process. The CLI accepts uncompressed files, gzip, and bzip2.
Wikidata JSON files should use the dump format with one entity object per line.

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
Redirect cycles and redirects to missing pages in a complete snapshot also stay unresolved.

The index contains direct item-valued claims at the best Wikidata rank for each
subject and property. Build a new index at a new path when refreshing a snapshot.
Use separate output directories for different runs. Full dumps and their indexes
require substantial disk space. MammoTab reads the Wikipedia dump twice, once for
the title and redirect catalog and once for extraction. Both the index build and
the combined export publish their output only after completion.

### Output and options

- `tables/` holds the CSV tables, and `json/` holds their metadata, aligned
  matrices, and link resolution status. CEA and CPA use zero-based body coordinates.
- `gt/` and `target/` hold the CEA, CTA, and CPA CSV files. CEA and CTA use Wikidata
  item IRIs. CPA reports directional property IDs such as `P17`.
- `mammostats_semtab.json` reports metrics for the exported tables. Its row and cell
  counts exclude headers. `manifest.json` records input names, edition, configuration,
  and seed.
- `--augment aliases=70` changes the text of eligible entity cells using aliases from
  the indexed language. Other modes are `acronyms`, `typos`, and `numbers`. Acronyms
  use the bundled English list. You can repeat `--augment MODE=PERCENT` and set
  `--seed` for repeatable changes. The statistics count actual changed cells.

### Optional local disambiguation model

Direct Wikidata links and unambiguous Wikipedia matches take precedence. For
ambiguous matches, MammoTab first checks type agreement against the other linked
cells in the column. You can pass an instruction-tuned local GGUF model to decide
cases that remain ambiguous. Its output is restricted to the indexed candidates,
with an option to abstain. NIL and lookups without candidates stay outside this step.

```sh
python -m pip install -r requirements-llm.txt
python mammotab.py run --index wikidata.sqlite --wiki enwiki --output mammotab_dataset_llm \
  --llm-model /path/to/local-model.gguf enwiki-pages-articles.xml.bz2
```

`llama-cpp-python` may require a compiler and CMake to install. Inference reads
only the local model and index at runtime. The export records the number of cases
sent to the model and the number it resolved.

### Standalone stages

`mammotab_extract.py` extracts Wikipedia tables and `mammotab_annotate.py` annotates
filtered tables. Existing commands using `mammotab_v3.py` or
`mammotab_wikidata.py` can keep those entry points.
Use `--index` or `MAMMOTAB_INDEX` for stages that read Wikidata.
The standalone annotation command accepts `--wikipedia-dump` repeatedly
when it needs redirect handling or complete-corpus NIL classification. Run
`python mammotab.py run --help` for the combined workflow and stage-specific
`--help` for individual commands.

Run the integration tests with `python -m unittest discover -s tests -v`.
Set `MAMMOTAB_TEST_MODEL` to a local GGUF to include the optional model check.

## License

The MammoTab tool is [AGPL](./LICENSE) licensed.

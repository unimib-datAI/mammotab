# English title conflicts for 1 November 2026

These lists record when the generator should abstain from assigning `NIL` to an
absent article. They contain only Wikipedia titles. They supply no item,
property, type, cell coordinate or prediction. The lists are specific to the
19 English Wikipedia shards dated 1 November 2026 and the Wikidata snapshot
dated 23 November 2026. A later sitelink does not establish that an article
existed on 1 November. The policy preserves uncertainty when evidence differs.

The original conflict list is unavailable. The files below document a new,
retrospective policy. Agreement with the earlier archive on these cases
cannot serve as independent evidence of accuracy.

## Evidence from the earlier archive

`enwiki_20261101_title_conflicts.txt` contains 749 distinct titles. The source
is `mammotab_dataset_en_2026-11-01-audited.zip` with SHA-256
`ee728b0f590b2f58e05392821555c79d489943e8453cd824ade1068ccb5915c6`.

The reconstruction reads each JSON table, skips its header and uses only
nonempty source links marked `unresolved` with an empty entity field.
Of 689,266 such links, 6,218 have a nonempty, unprefixed normalized target
absent from the complete XML catalog. The filter excludes templates, markup,
Unicode control and formatting characters, and bare item identifiers.
It retains 4,290 observations. The resulting 749 keys and their frequencies
match the independently tabulated aligned differences in `titoli_osservati.csv`
(SHA-256 `6eaaa08ff1acd7d7ba3dddb9b05f27950aab18439d0c24df54eeb30f82bc9e86`).
The reconstruction uses no assigned labels from the rebuilt archive.

With the complete `WikipediaCatalog` used for generation, call
`verify_observed_conflicts(audited_zip, catalog)` from
[`utilities.title_conflicts`](../utilities/title_conflicts.py). It checks the
archive digest, reconstructs the keys and verifies the frequencies. The
frequency digest covers sorted UTF-8 lines with the title, a tab, the decimal
count and LF.

## Additional evidence from Wikidata

`enwiki_20261101_additional_conflicts.txt` contains 1,434 more titles. The
unmodified input was `mammotab_dataset_en_2026-11-01-rebuilt.zip` with SHA-256
`21aac51e0010b6ce46df77647997e2ec24c59c31a4af67238130ef7787e1f731`.
The scan covered all 1,717,199 tables in the matching generation checkpoint.
It verified the complete sequence of compressed table records against SHA-256
`3575653652b86d402051b6ac82a12070b1bea2d775fc87c1eb348d5cde9ddd63`.

To reproduce the second list, collect the normalized source links
(`title_key(link, link=True)`) of all body cells with status `nil` in the
unmodified reconstruction. Keep titles absent from the complete catalog that
also occur as exact English sitelinks in the indexed Wikidata snapshot
(`SELECT DISTINCT title FROM titles WHERE wiki='enwiki'`). Subtract the first
list. This rule uses sitelink presence only. It never takes an item from the
sitelink as the answer. The index SHA-256 is
`8b06b03c9b38ef4b1aa399f1a56f8ee062b470808ba1321e85f320bb64a6273c`.

Of 1,683,674 distinct titles underlying 2,947,422 NIL cells, 1,568 have exact
sitelinks. The first list already covers 134 of them. The 1,434 additional
titles affect 3,612 cells in 2,439 tables. Three of those titles occur on
the new table `enwiki-83996453-13`, one each for men's solo, women's solo
and mixed double sculls in coastal rowing. The remaining 1,431 affect
3,609 cells in 2,438 tables.

## Use and integrity

Pass the result of `load_title_conflicts(catalog=catalog, include_additional=True)`
to `TableAnnotator` as `wikipedia_title_conflicts` for this edition. The default
loads only the first list. With both lists, the 2,183 distinct titles cover
7,974 original NIL cells in 5,530 distinct tables before any subsequent
eligibility checks. The first list accounts for 4,362 cells, including 72
in newly extracted tables. These figures describe the input to the policy.
The output can differ after the generator reapplies its table filters.

Each list uses UTF-8 without a BOM, sorted by Unicode code point, with one
unique normalized title per line and an LF after the final title.

| List | SHA-256 |
|---|---|
| Earlier unresolved targets | `1abe50d03f55c6de5208e578a4e756e0d59b3c220e64c62b767e1878da026c52` |
| Additional sitelink conflicts | `32f4a9fa40b1de69c3e2d1ea88ef77d40cf9b40e76414256a890d6eb2fd95b32` |
| Sorted union | `71424dd5b0359f711c97183cce2c19acbfd4dac56aee0cbcb1d66a53f295691e` |

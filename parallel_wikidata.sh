#!/bin/bash
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit
shopt -s nullglob
folders=(wiki_tables_filtered/*/)
((${#folders[@]})) || exit 0
mkdir -p outlog_wikidata || exit

printf '%s\0' "${folders[@]}" |
    xargs -0 -n 1 -P 5 bash -c '
        folder=${1%/}
        shard=${folder##*/}
        python "$0/mammotab_annotate.py" wiki_tables_filtered "$shard" wiki_tables_enriched \
            > "outlog_wikidata/$shard.out" 2> "outlog_wikidata/$shard.err" ||
            printf "failed %s\n" "$shard" >> fails_wikidata.log
    ' "$script_dir"

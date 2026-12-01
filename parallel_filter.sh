#!/bin/bash
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit
shopt -s nullglob
folders=(wiki_tables/*/)
((${#folders[@]})) || exit 0
mkdir -p outlog_filter || exit

printf '%s\0' "${folders[@]}" |
    xargs -0 -n 1 -P 8 bash -c '
        folder=${1%/}
        shard=${folder##*/}
        python "$0/mammotab_filter.py" wiki_tables "$shard" wiki_tables_filtered \
            > "outlog_filter/$shard.out" 2> "outlog_filter/$shard.err" ||
            printf "failed %s\n" "$shard" >> fails_filter.log
    ' "$script_dir"

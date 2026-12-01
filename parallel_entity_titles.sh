#!/bin/bash
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit
shopt -s nullglob
dumps=(enwiki-*.bz2)
((${#dumps[@]})) || exit 0
mkdir -p outlog_entity_titles || exit

printf '%s\0' "${dumps[@]}" |
    xargs -0 -n 1 -P 4 bash -c '
        python "$0/mammotab_entity_titles.py" "$1" > "outlog_entity_titles/$1.out" 2> "outlog_entity_titles/$1.err" ||
            printf "failed %s\n" "$1" >> fails.log
    ' "$script_dir"

# Contextual identity review for English Wikipedia

The 1 November 2026 Wikipedia tables were checked against the 23 November 2026 Wikidata index. The archive used to identify these cases has SHA-256 `77bca578f6a1ea88b0086dd3b9ab9f7faf54d000b9b26df82aaec6eea8a00d69`.

[The implementation](../utilities/identity_guards.py) preserves Wikipedia links for inspection. Each explicit decision requires the original item and person type, an English page ID, a role, the exact mention and a second field from the same row. The original annotation must be either a direct title matching the mention or an unlinked column transfer. A replacement also requires a human item with the reviewed occupation in the active index. Otherwise the routine abstains. The exporter represents an abstention as `UNKNOWN` when the cell is a target. It never uses `NIL` to express this uncertainty.

## Reviewed replacements

| Mention and role | Source evidence | Wikidata decision |
| --- | --- | --- |
| Rosalind Brett, author | [Bibliography](https://en.wikipedia.org/w/index.php?oldid=1377445149) lists the reviewed Harlequin numbers. [Two separate links in 1964](https://en.wikipedia.org/w/index.php?oldid=1193717424) resolve to the same [swimmer born in 1979](https://en.wikipedia.org/w/index.php?oldid=1369414029). | 15 cells from Q7367221 to [Q15430473](https://www.wikidata.org/wiki/Q15430473) |
| Bob Wickersham, director | [Four animated shorts](https://en.wikipedia.org/w/index.php?oldid=1378151159) predate the [politician's birth](https://en.wikipedia.org/w/index.php?oldid=1365516376). The animator uses Bob and Robert. | 4 cells from Q139236508 to [Q29363531](https://www.wikidata.org/wiki/Q29363531) |
| Bill Barron, artist | The titles and labels in [Muse Records](https://en.wikipedia.org/w/index.php?oldid=1349771333) and [Van Gelder Studio](https://en.wikipedia.org/w/index.php?oldid=1379593327) match the [saxophonist's discography](https://en.wikipedia.org/w/index.php?oldid=1339058957). Some years differ across these sources. | 4 cells from Q4908051 to [Q861928](https://www.wikidata.org/wiki/Q861928) |
| Dilip Ray, director | The [director's filmography](https://en.wikipedia.org/w/index.php?oldid=1376670217) gives his birth name and the three films and years in [Anup Kumar's credits](https://en.wikipedia.org/w/index.php?oldid=1382383356). | 3 cells from Q5276809 to [Q30604191](https://www.wikidata.org/wiki/Q30604191) |
| Shigeru Ban, name | In the [architects table](https://en.wikipedia.org/w/index.php?oldid=1280676278), the row with 播繁 and 1938 identifies the structural engineer. The linked row with 坂茂 and 1957 retains its original item. | 1 cell from Q526725 to [Q11498752](https://www.wikidata.org/wiki/Q11498752) |
| Troy Smith, player | The [1999 draft](https://en.wikipedia.org/w/index.php?oldid=1372861714) and the [receiver's biography](https://en.wikipedia.org/w/index.php?oldid=1366528658) agree on the year, East Carolina, the Eagles and the position. The overall pick number differs. | 1 cell from Q3055549 to [Q7846963](https://www.wikidata.org/wiki/Q7846963) |

## Reviewed abstentions

- Tim Daniels appears in the [1975](https://en.wikipedia.org/w/index.php?oldid=1376422672) and [1978](https://en.wikipedia.org/w/index.php?oldid=1376899654) country charts before the [cricketer](https://en.wikipedia.org/w/index.php?oldid=1370665231) was born.
- Tang Sheng directed the [1973 films](https://en.wikipedia.org/w/index.php?oldid=1330083423) before the [tennis player](https://en.wikipedia.org/w/index.php?oldid=1381137621) was born.
- The [Central Studios](https://en.wikipedia.org/w/index.php?oldid=1378091325) credits for B. Narayan Rao date from 1938, 1940 and 1945. The linked [politician](https://en.wikipedia.org/w/index.php?oldid=1349786795) was born in 1955.
- Tim Lovell played for Maine in [1995](https://en.wikipedia.org/w/index.php?oldid=1351407373) and [1995–96](https://en.wikipedia.org/w/index.php?oldid=1378730734). The [younger player's biography](https://en.wikipedia.org/w/index.php?oldid=1374822652) identifies his father as the Maine player. Both copies of the 1995 game fall below the existing minimum of three items in a body column after the correction.

## General checks on automatic transfers

The archived transfer pass compares only exact linked donors in the same `Name` column. A conflict requires all donors to contradict the recipient. The first check compares years in a single birth field and uses a gap of more than ten years. The second requires different explicitly linked fathers and a unique P22 matching the donors. Missing or conflicting donor evidence cannot establish that contradiction. See the [Smyth](https://en.wikipedia.org/w/index.php?oldid=1380599902), [Sobieski](https://en.wikipedia.org/w/index.php?oldid=1289310721) and [Ottoman](https://en.wikipedia.org/w/index.php?oldid=1381981206) examples.

The calendar threshold is a conservative heuristic developed on these cases. The archive check verifies repairs on known examples. Estimating precision on unseen tables requires a separate sample. The 65 original coordinates comprise 20 direct titles and 45 transfers. The six reviewed items cover 28 cells, 33 cells become unknown in retained tables, and four cells belong to the two excluded copies of the game. These are counts of exported coordinates, including duplicates.

Run the [unit tests](../tests/test_identity_guards.py) from the project root with `python3 -B -m unittest discover -s tests -p test_identity_guards.py`.

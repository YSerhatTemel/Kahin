# Sample levels

Thirty levels for the playtest. L01–L12 were the first set; L13–L30 were added on
11 December 2026. Every move limit was set on greedy play with `python/tools/calibrate.py`
(for L13–L30 the target greedy win rate is in the table), so that the set spans easy to hard;
the other agents' win rates are measured, not designed. Win rates: 100 games per level and
agent (MCTS-1000: 20), all from the same boards (`results/py-summary-all.csv`).

| Level | Name | Board | Colors | Goals | Moves | Greedy target | Random | Greedy | MCTS-50 | MCTS-200 | MCTS-1000 |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| L01 | First steps | 8×8 | 5 | color 0 ×30 | 15 | – | 26% | 97% | 89% | 100% | 100% |
| L02 | Two colors | 8×8 | 5 | color 1 ×40, color 3 ×40 | 18 | – | 2% | 90% | 83% | 97% | 100% |
| L03 | Thin ice | 8×8 | 5 | all ice | 12 | – | 6% | 90% | 97% | 99% | 100% |
| L04 | Crates | 8×8 | 5 | all box | 14 | – | 1% | 82% | 98% | 98% | 100% |
| L05 | Octagon | 9×9 shaped | 5 | color 2 ×45, color 4 ×45 | 18 | – | 0% | 79% | 78% | 99% | 100% |
| L06 | Stone ring | 8×8 | 5 | all stone | 16 | – | 4% | 66% | 91% | 99% | 100% |
| L07 | Double ice | 8×8 | 5 | all ice | 16 | – | 1% | 60% | 82% | 95% | 95% |
| L08 | Six colors | 8×8 | 6 | color 0 ×30, color 5 ×30 | 21 | – | 1% | 52% | 50% | 76% | 100% |
| L09 | Locked corners | 8×8 | 5 | all box, all ice | 15 | – | 1% | 55% | 49% | 72% | 85% |
| L10 | Pillars | 9×9 | 5 | all stone, color 1 ×30 | 10 | – | 0% | 43% | 43% | 69% | 65% |
| L11 | Frozen floor | 8×8 | 6 | all ice | 16 | – | 0% | 32% | 54% | 76% | 75% |
| L12 | Fortress | 9×9 | 6 | all ice | 16 | – | 2% | 29% | 53% | 59% | 50% |
| L13 | Diamond | 9×9 shaped | 5 | color 2 ×36 | 13 | 55% | 0% | 55% | 61% | 83% | 95% |
| L14 | Ice river | 8×8 | 5 | all ice | 12 | 75% | 1% | 79% | 81% | 96% | 100% |
| L15 | Crate wall | 8×8 | 5 | all box | 15 | 95% | 16% | 98% | 99% | 99% | 100% |
| L16 | Checkerboard | 8×8 | 5 | all ice | 12 | 65% | 1% | 66% | 73% | 89% | 90% |
| L17 | Twin rooms | 9×8 shaped | 5 | color 0 ×25, color 4 ×25 | 13 | 50% | 4% | 54% | 62% | 75% | 90% |
| L18 | Stone garden | 8×8 | 5 | all stone, color 3 ×20 | 12 | 45% | 4% | 47% | 64% | 80% | 85% |
| L19 | Narrow pass | 6×9 | 5 | color 1 ×30 | 12 | 70% | 8% | 69% | 66% | 91% | 95% |
| L20 | Deep freeze | 8×8 | 5 | all ice | 14 | 40% | 0% | 36% | 53% | 80% | 90% |
| L21 | Crate corners | 9×9 | 5 | all box, all ice | 13 | 70% | 0% | 71% | 78% | 96% | 100% |
| L22 | Hourglass | 8×9 shaped | 5 | all ice | 11 | 75% | 1% | 74% | 94% | 97% | 100% |
| L23 | Six-color crates | 8×8 | 6 | all box | 15 | 85% | 16% | 86% | 95% | 98% | 100% |
| L24 | Stone rows | 9×9 | 5 | all stone | 14 | 35% | 2% | 32% | 52% | 69% | 70% |
| L25 | Cellar | 8×8 | 5 | all box | 12 | 80% | 1% | 80% | 81% | 91% | 100% |
| L26 | Islands | 9×9 shaped | 5 | color 2 ×30, color 3 ×30 | 15 | 30% | 1% | 29% | 39% | 63% | 75% |
| L27 | Three goals | 8×8 | 5 | color 0 ×20, all ice, all box | 12 | 60% | 0% | 56% | 55% | 83% | 85% |
| L28 | Cross | 9×9 shaped | 5 | all ice | 14 | 90% | 8% | 89% | 98% | 100% | 100% |
| L29 | Vault | 9×9 | 5 | all stone, all box | 14 | 25% | 0% | 25% | 23% | 59% | 60% |
| L30 | Final exam | 9×9 | 6 | all ice, all stone | 20 | 20% | 0% | 21% | 40% | 69% | 65% |

Grid characters (RULES.md): `.` random tile, `#` void, `B` box, `S` stone (two hits),
`I` one layer of ice, `D` two layers of ice.

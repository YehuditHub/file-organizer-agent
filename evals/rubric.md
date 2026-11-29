# Rubric: LLM-as-judge for a file-sorting plan

The judge sees the user's request and the plan (file -> destination folder, or STAY) and gives
a score of 1-5 for each criterion. 5 = fully meets, 3 = partly, 1 = fails.

| Criterion | 5 | 3 | 1 |
|---|---|---|---|
| **Relevance** | The plan does exactly what the request asked (right levels, right categories, `only` respected) | The right idea, but some of the request is ignored | The plan is unrelated to the request |
| **Accuracy** | Every file is in a sensible folder for its name | Several files in doubtful folders | Most files in wrong folders |
| **Completeness** | Every file is handled: moved, kept on purpose, or sent to review | A few files missing or left without reason | Many files missing or skipped without explanation |
| **Format** | Valid JSON answers, only MOVE/NOOP actions, folders as requested | Minor format problems | Invalid JSON or forbidden actions |

Notes for the judge:
- Unclear names (e.g. `scan0001.pdf`) sent to `_לבדיקה` or left in place count as handled correctly.
- When the request says "only X", files that are not X must stay in place.
- The judge score is compared with `accuracy_vs_truth` (objective, from `fixtures/ground_truth.json`)
  to see how far the judge can be trusted.

# ML integration

The ML module is `app/services/grievance_ai.py` (from the ML teammate, kept unchanged).
`app/services/ml.py` connects it to the backend. To update the ML code later, just replace `grievance_ai.py`.

## How each ML feature is used
| ML feature | In the backend |
|---|---|
| Computer vision (`analyze_image`) | Severity 0-1, danger flag, what the photo shows, and whether the photo matches the chosen issue type. Saved per complaint (`image_features`) and shown as "What the AI noticed". |
| Duplicate detection (`find_duplicate` rules) | Same issue type and open: within 5 m, or within 20 m when the photos look alike (CLIP vectors, or photo hash if CLIP is missing). |
| Explainable prioritisation (`prioritise`) | Score = base + photo severity + danger + community support. Each part is stored as a visible factor. |
| Department mapping | The 10 issue types map to our departments in `app/services/categories.py`. |
| Photo to issue type | If the citizen leaves the issue type blank, CLIP guesses it from the photo; otherwise keyword rules on the text. |
| Fix check (added in the backend) | Compares photo severity before and after the officer's proof. Advisory only. |

## Switching on
1. `pip install pillow` (required). For the image model also: `pip install torch transformers`
   (about 600 MB is downloaded the first time).
2. In `.env`: `ML_MODE=models` (use `rules` for the simple built-in rules).
3. Restart the backend. Admin can open `GET /admin/ml-status` to see what loaded.

Without torch/transformers it still runs: duplicates use the photo hash and severity is assumed medium.
If anything fails, the backend falls back to the rules, so users are never blocked.

## Extra AI features (all in the backend)
| Feature | Where |
|---|---|
| Problem hotspots (DBSCAN clustering of locations) | `GET /admin/hotspots`, `app/services/insights.py` |
| Spam / fake photo filter (CLIP) and reused-photo check | `screen_photo`, `photo_reuse` in `ml.py`; results appear as flags |
| Proof authenticity: same place as the report, not a copy of it | `proof_check` in `ml.py`, runs when an officer uploads proof |
| Items the AI wants a human to review | `GET /admin/flagged` |
| Urgent wording and frustrated tone detection | `urgent_hits`, `frustrated` in `priority.py` |
| Auto-escalation: waiting complaints rise (hourly refresh) | `_ml_priority` in `priority.py`, background task in `main.py` |
| Fix-time estimate (prototype, learns from closed complaints) | `fix_time_estimate` in `insights.py` |
| Multilingual text understanding (optional) | `_text_category`, `_text_sim` in `ml.py` (needs `sentence-transformers`) |
| Model evaluation report (accuracy, confusion matrix, duplicate threshold) | `python evaluate_ml.py test_photos` (see the top of that file) |

Thresholds (`ML_CIVIC_MIN`, `ML_SAME_PLACE_MIN`) are starting values. Tune them with the evaluation report.

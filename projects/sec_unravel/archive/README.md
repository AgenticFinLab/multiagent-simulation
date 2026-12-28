# Archived Exploratory Modules

This directory preserves earlier exploratory scripts that are excluded from the frozen **SEC-Unravel** dual-ruler release protocol (`eval/` and `tests/`). None of the files here are imported by the release pipeline, frozen table generator, figure scripts, or test suite.

- `anchor_store.py`: Cached baseline anchor lookup superseded by strictly zero-cache evaluation (`reprice_eval.py` and `quiz_eval.py`).
- `bilateral_eval.py`: Legacy DCF bilateral recovery and pilot-20 selection helpers superseded by the 7-level ordinal repricing ruler (`reprice_build.py`, `freeze_tables.py`).
- `bsau_ctrl.py`, `bsau_prompts.py`, `test_bsau.py`: Earlier front-end atomic exploration controller and unit tests (core sufficiency filter prompt extracted cleanly to `eval/filter_prompts.py`).
- `slot_control.py`, `ctrl_runs.py`: Earlier 7-slot statutory checklist and evasion ledger runner.
- `evidence_eval.py`: Legacy HFRR/evidence summary utility superseded by `eval/freeze_tables.py`.

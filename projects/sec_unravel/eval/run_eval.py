"""Command-line entrypoint for running SEC-Unravel Experiments 1-3 and scoring.

Supports direct API execution across configured OpenAI-compatible, Anthropic, and
Gemini endpoints as well as offline --mock verification and --limit smoke tests.
"""

import json
import logging
import argparse

from .eval_config import load_env, load_eval
from .agent_runner import EvalRunner, load_issues
from .metric_eval import load_meta, load_jsonl, run_judges, score_all


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for SEC-Unravel evaluation stages."""
    parser = argparse.ArgumentParser(description="Run SEC-Unravel evaluation suite.")
    parser.add_argument(
        "--config",
        type=str,
        default="projects/sec_unravel/configs/eval.yml",
        help="Path to eval.yml configuration file.",
    )
    parser.add_argument(
        "--stage",
        type=str,
        required=True,
        choices=(
            "smoke",
            "exp1",
            "exp2",
            "judge",
            "score",
        ),
        help="Execution stage to run.",
    )
    parser.add_argument(
        "--models",
        type=str,
        default="",
        help="Optional comma-separated model aliases overriding config roster.",
    )
    parser.add_argument(
        "--conditions",
        type=str,
        default="",
        help="Optional comma-separated conditions overriding Exp 2/3 roster.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional positive cap on number of issues (e.g., 15 for smoke test).",
    )
    parser.add_argument(
        "--reid-only",
        action="store_true",
        help="Restrict evaluation to the 47-issue strict blind reid_pass subset.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use deterministic offline mock LLM backend (zero API cost).",
    )
    parser.add_argument(
        "--env-file",
        type=str,
        default=".env",
        help="Optional path to .env file with API keys.",
    )
    return parser


def split_csv(raw: str) -> tuple[str, ...]:
    """Split a comma-separated CLI option into a clean tuple of strings."""
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def pick_models(
    override: tuple[str, ...],
    default_roster: tuple[str, ...],
    is_mock: bool,
) -> tuple[str, ...]:
    """Resolve the active model alias tuple honoring CLI override and mock mode."""
    if override:
        return override
    if is_mock:
        return ("mock_llm",)
    return default_roster


def main() -> None:
    """Parse CLI arguments and dispatch the requested evaluation stage."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    exp = eval_cfg.experiment

    data_path = (
        eval_cfg.data.reid47_path if args.reid_only else eval_cfg.data.issues_path
    )
    limit = args.limit if args.limit > 0 else (5 if args.stage == "smoke" else 0)
    issues = load_issues(data_path, limit=limit)
    logging.info("Loaded %d issues from %s", len(issues), str(data_path))

    runner = EvalRunner(eval_cfg, force_mock=args.mock)
    ov_models = split_csv(args.models)
    ov_conds = split_csv(args.conditions)

    if args.stage == "smoke":
        models = pick_models(ov_models, exp.exp2_models[:1], args.mock)
        smoke_exp2 = (
            "short_seller",
            "free_sec",
            "debate_only",
            "oracle_full",
        )
        runner.run_exp1(issues, models)
        runner.run_multi("exp2", issues, models, ov_conds or smoke_exp2, ("v1",))
        score_all(eval_cfg, eval_cfg.data.output_dir / "metrics_summary.json")
        return

    if args.stage == "exp1":
        models = pick_models(ov_models, exp.exp1_models, args.mock)
        runner.run_exp1(issues, models)
        return

    if args.stage == "exp2":
        models = pick_models(ov_models, exp.exp2_models, args.mock)
        conds = ov_conds or exp.exp2_conditions
        runner.run_multi("exp2", issues, models, conds, exp.prompt_variants)
        return

    if args.stage == "judge":
        out_dir = eval_cfg.data.output_dir
        issues_by_id = {r["eval_id"]: r for r in issues}
        meta = load_meta(eval_cfg.data.metadata_path)
        multi = load_jsonl(out_dir / "exp2_results.jsonl")
        if ov_models:
            keep_m = set(ov_models)
            multi = [r for r in multi if r.get("model") in keep_m]
        if ov_conds:
            keep_c = set(ov_conds)
            multi = [r for r in multi if r.get("condition") in keep_c]
        if args.limit > 0:
            keep_ids = set(issues_by_id.keys())
            multi = [r for r in multi if r.get("eval_id") in keep_ids]
        res = run_judges(
            eval_cfg,
            multi,
            issues_by_id,
            force_mock=args.mock,
            meta=meta,
        )
        jpath = out_dir / "judge_summary.json"
        jpath.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        logging.info("Wrote Judge Ensemble summary to %s", str(jpath))
        return

    if args.stage == "score":
        score_all(eval_cfg, eval_cfg.data.output_dir / "metrics_summary.json")


if __name__ == "__main__":
    main()

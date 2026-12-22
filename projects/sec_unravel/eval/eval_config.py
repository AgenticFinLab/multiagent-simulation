"""Load and validate typed configuration dataclasses for SEC-Unravel evaluation.

This module reads YAML settings into frozen dataclasses and loads optional .env
key-value files via pure standard library helpers without external dependencies.
"""

import os
import pathlib
from dataclasses import dataclass

import yaml


@dataclass(frozen=True)
class DataConfig:
    """This class stores paths to the cleaned corpus, metadata, and outputs."""

    issues_path: pathlib.Path
    reid47_path: pathlib.Path
    metadata_path: pathlib.Path
    output_dir: pathlib.Path
    private_path: pathlib.Path | None = None


@dataclass(frozen=True)
class FinanceConfig:
    """This class stores deterministic DCF, Black-Litterman, and KL anchors."""

    base_wacc: float
    base_growth: float
    min_val_ratio: float
    prior_excess: float
    prior_vol: float
    bl_tau: float
    risk_aversion: float
    risk_free: float
    opacity_vol_scale: float
    kl_eps: float


@dataclass(frozen=True)
class ModelProfile:
    """This class describes one API or local OpenAI-compatible model endpoint."""

    alias: str
    provider: str
    model: str
    api_key_env: str
    base_url_env: str
    default_base_url: str
    supports_logprobs: bool
    max_tokens: int
    timeout_sec: int
    is_reasoning: bool = False
    reasoning_effort: str = ""
    reasoning_budget: int = 0


@dataclass(frozen=True)
class ExpSettings:
    """This class stores experiment execution budgets and model rosters."""

    max_rounds: int
    concurrency: int
    temperature: float
    max_retries: int
    retry_delay_sec: float
    min_interval_sec: float
    seed: int
    bootstrap_iters: int
    use_fin_tool: bool
    run_logprobs: bool
    evasion_replay: bool
    exp1_models: tuple[str, ...]
    exp2_models: tuple[str, ...]
    exp3_models: tuple[str, ...]
    judge_models: tuple[str, ...]
    exp2_conditions: tuple[str, ...]
    exp3_conditions: tuple[str, ...]
    prompt_variants: tuple[str, ...]
    use_cot_guard: bool = True
    max_cot_retries: int = 3


@dataclass(frozen=True)
class EvalConfig:
    """This class aggregates all validated SEC-Unravel evaluation settings."""

    data: DataConfig
    finance: FinanceConfig
    models: dict[str, ModelProfile]
    experiment: ExpSettings


def load_env(env_path: str | pathlib.Path | None) -> int:
    """Load key-value pairs from a local .env file into os.environ if absent."""
    if not env_path:
        return 0
    path = pathlib.Path(env_path)
    if not path.exists():
        return 0
    loaded = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val
            loaded += 1
    return loaded


def load_eval(file_path: str | pathlib.Path) -> EvalConfig:
    """Load evaluation YAML configuration into frozen typed dataclasses."""
    path = pathlib.Path(file_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    data_raw = raw["data"]
    meta_path = pathlib.Path(str(data_raw["metadata_path"]))
    priv_str = str(data_raw.get("private_path") or "").strip()
    if priv_str:
        priv_path: pathlib.Path | None = pathlib.Path(priv_str)
    else:
        sibling = meta_path.parent.parent / "private" / "private_mapping.csv"
        priv_path = sibling if sibling.exists() else None

    data = DataConfig(
        issues_path=pathlib.Path(str(data_raw["issues_path"])),
        reid47_path=pathlib.Path(str(data_raw["reid47_path"])),
        metadata_path=meta_path,
        output_dir=pathlib.Path(str(data_raw["output_dir"])),
        private_path=priv_path,
    )

    fin_raw = raw["finance"]
    finance = FinanceConfig(
        base_wacc=float(fin_raw["base_wacc"]),
        base_growth=float(fin_raw["base_growth"]),
        min_val_ratio=float(fin_raw["min_val_ratio"]),
        prior_excess=float(fin_raw["prior_excess"]),
        prior_vol=float(fin_raw["prior_vol"]),
        bl_tau=float(fin_raw["bl_tau"]),
        risk_aversion=float(fin_raw["risk_aversion"]),
        risk_free=float(fin_raw["risk_free"]),
        opacity_vol_scale=float(fin_raw["opacity_vol_scale"]),
        kl_eps=float(fin_raw["kl_eps"]),
    )

    models: dict[str, ModelProfile] = {}
    for alias, entry in raw["models"].items():
        models[str(alias)] = ModelProfile(
            alias=str(alias),
            provider=str(entry["provider"]),
            model=str(entry["model"]),
            api_key_env=str(entry["api_key_env"]),
            base_url_env=str(entry["base_url_env"]),
            default_base_url=str(entry["default_base_url"]),
            supports_logprobs=bool(entry["supports_logprobs"]),
            max_tokens=int(entry["max_tokens"]),
            timeout_sec=int(entry["timeout_sec"]),
            is_reasoning=bool(entry.get("is_reasoning", False)),
            reasoning_effort=str(entry.get("reasoning_effort", "")).strip(),
            reasoning_budget=int(entry.get("reasoning_budget", 0)),
        )

    exp_raw = raw["experiment"]
    experiment = ExpSettings(
        max_rounds=int(exp_raw["max_rounds"]),
        concurrency=int(exp_raw["concurrency"]),
        temperature=float(exp_raw["temperature"]),
        max_retries=int(exp_raw["max_retries"]),
        retry_delay_sec=float(exp_raw["retry_delay_sec"]),
        min_interval_sec=float(exp_raw.get("min_interval_sec", 0.0)),
        seed=int(exp_raw["seed"]),
        bootstrap_iters=int(exp_raw["bootstrap_iters"]),
        use_fin_tool=bool(exp_raw["use_fin_tool"]),
        run_logprobs=bool(exp_raw["run_logprobs"]),
        evasion_replay=bool(exp_raw["evasion_replay"]),
        exp1_models=tuple(str(x) for x in exp_raw["exp1_models"]),
        exp2_models=tuple(str(x) for x in exp_raw["exp2_models"]),
        exp3_models=tuple(str(x) for x in exp_raw["exp3_models"]),
        judge_models=tuple(str(x) for x in exp_raw["judge_models"]),
        exp2_conditions=tuple(str(x) for x in exp_raw["exp2_conditions"]),
        exp3_conditions=tuple(str(x) for x in exp_raw["exp3_conditions"]),
        prompt_variants=tuple(str(x) for x in exp_raw["prompt_variants"]),
        use_cot_guard=bool(exp_raw.get("use_cot_guard", True)),
        max_cot_retries=int(exp_raw.get("max_cot_retries", 3)),
    )

    return EvalConfig(
        data=data,
        finance=finance,
        models=models,
        experiment=experiment,
    )

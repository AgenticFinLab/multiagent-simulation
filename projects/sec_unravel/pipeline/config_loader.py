"""Load and validate typed configuration dataclasses for the SEC-Unravel pipeline.

All pipeline hyperparameters, EDGAR endpoints, date splits, filter bounds, and
output paths are read from YAML via explicit attribute access.
"""

import pathlib
from dataclasses import dataclass

import yaml


@dataclass(frozen=True)
class EdgarConfig:
    """This class stores SEC EDGAR HTTP endpoint and pacing settings."""

    user_agent: str
    efts_url: str
    submissions_url: str
    archive_base: str
    request_delay_sec: float
    timeout_sec: int
    max_retries: int
    efts_page_size: int


@dataclass(frozen=True)
class SplitWindow:
    """This class represents a start and end date window for EDGAR queries."""

    name: str
    start_date: str
    end_date: str


@dataclass(frozen=True)
class ThemeQuery:
    """This class pairs a disclosure omission theme label with an EFTS query."""

    name: str
    query: str


@dataclass(frozen=True)
class FilterConfig:
    """This class stores thread filtering and excerpt extraction thresholds."""

    allowed_forms: tuple[str, ...]
    excluded_re_forms: tuple[str, ...]
    window_days: int
    min_substantive_chars: int
    max_closure_chars: int
    max_extension_chars: int
    max_d0_excerpt_chars: int
    max_per_theme: int
    fetch_d0_excerpts: bool


@dataclass(frozen=True)
class MaskConfig:
    """This class stores anti-lookahead entity and date masking settings."""

    company_token: str
    ticker_token: str
    cik_token: str
    mask_dates: bool
    mask_entity: bool


@dataclass(frozen=True)
class OutputConfig:
    """This class stores output directory names for cleaned pipeline artifacts."""

    root_dir: str
    raw_subdir: str
    cleaned_subdir: str
    masked_subdir: str
    write_markdown: bool


@dataclass(frozen=True)
class PipelineConfig:
    """This class aggregates all validated SEC-Unravel pipeline settings."""

    edgar: EdgarConfig
    splits: dict[str, SplitWindow]
    themes: tuple[ThemeQuery, ...]
    filters: FilterConfig
    masking: MaskConfig
    output: OutputConfig


def load_pipeline(config_path: str | pathlib.Path) -> PipelineConfig:
    """Load pipeline YAML settings into frozen typed dataclasses."""
    path = pathlib.Path(config_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    edgar_raw = raw["edgar"]
    edgar = EdgarConfig(
        user_agent=str(edgar_raw["user_agent"]),
        efts_url=str(edgar_raw["efts_url"]),
        submissions_url=str(edgar_raw["submissions_url"]),
        archive_base=str(edgar_raw["archive_base"]),
        request_delay_sec=float(edgar_raw["request_delay_sec"]),
        timeout_sec=int(edgar_raw["timeout_sec"]),
        max_retries=int(edgar_raw["max_retries"]),
        efts_page_size=int(edgar_raw["efts_page_size"]),
    )

    splits = {
        key: SplitWindow(
            name=str(key),
            start_date=str(val["start_date"]),
            end_date=str(val["end_date"]),
        )
        for key, val in raw["splits"].items()
    }

    themes = tuple(
        ThemeQuery(name=str(item["name"]), query=str(item["query"]))
        for item in raw["themes"]
    )

    flt_raw = raw["filter"]
    filters = FilterConfig(
        allowed_forms=tuple(str(x) for x in flt_raw["allowed_forms"]),
        excluded_re_forms=tuple(str(x) for x in flt_raw["excluded_re_forms"]),
        window_days=int(flt_raw["window_days"]),
        min_substantive_chars=int(flt_raw["min_substantive_chars"]),
        max_closure_chars=int(flt_raw["max_closure_chars"]),
        max_extension_chars=int(flt_raw["max_extension_chars"]),
        max_d0_excerpt_chars=int(flt_raw["max_d0_excerpt_chars"]),
        max_per_theme=int(flt_raw["max_per_theme"]),
        fetch_d0_excerpts=bool(flt_raw["fetch_d0_excerpts"]),
    )

    msk_raw = raw["masking"]
    masking = MaskConfig(
        company_token=str(msk_raw["company_token"]),
        ticker_token=str(msk_raw["ticker_token"]),
        cik_token=str(msk_raw["cik_token"]),
        mask_dates=bool(msk_raw["mask_dates"]),
        mask_entity=bool(msk_raw["mask_entity"]),
    )

    out_raw = raw["output"]
    output = OutputConfig(
        root_dir=str(out_raw["root_dir"]),
        raw_subdir=str(out_raw["raw_subdir"]),
        cleaned_subdir=str(out_raw["cleaned_subdir"]),
        masked_subdir=str(out_raw["masked_subdir"]),
        write_markdown=bool(out_raw["write_markdown"]),
    )

    return PipelineConfig(
        edgar=edgar,
        splits=splits,
        themes=themes,
        filters=filters,
        masking=masking,
        output=output,
    )

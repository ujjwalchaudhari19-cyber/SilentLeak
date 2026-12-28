import re
from datetime import date
from math import isclose
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    model_validator,
)

Verdict = Literal["real_leak", "false_alarm"]
Mode = Literal["rupee_loss", "scikit_learn"]


def safe_label(value: str) -> str:
    """Reject obvious contact data or raw identifiers in aggregate labels."""
    if (
        not value.strip()
        or not value.isprintable()
        or "@" in value
        or re.search(
            r"(?:\d[ -]?){10,}|(?:order|customer|transaction)[_ #:-]+(?:id|[0-9])",
            value,
            re.IGNORECASE,
        )
    ):
        raise ValueError("Expected an aggregate label")
    return value


Label = Annotated[str, AfterValidator(safe_label)]
Rate = Annotated[float, Field(ge=0, le=100)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Node(Contract):
    group: Label
    drop_pct: float
    status: Label
    explains_pct: float | None = None


class Baseline(Contract):
    wk_minus_4: float
    wk_minus_3: float
    wk_minus_2: float
    wk_minus_1: float
    median: float
    actual: float


class Sales(Contract):
    date: date
    sales_inr: float
    normal_min_inr: float
    normal_max_inr: float


class SlicePoint(Contract):
    date: date
    success_rate: Rate
    attempts: NonNegativeInt
    successes: NonNegativeInt

    @model_validator(mode="after")
    def check_counts(self):
        if self.successes > self.attempts:
            raise ValueError("Successes exceed attempts")
        return self


class ConfidenceScore(Contract):
    score: int = Field(ge=0, le=100)
    label: Literal["high", "medium", "low"]
    statistical_strength: float = Field(ge=0)
    sample_size_adequacy: float = Field(ge=0)
    baseline_stability: float = Field(ge=0)
    consistency: float = Field(ge=0)


class RevenueForecast(Contract):
    projected_7d_loss_inr: NonNegativeFloat
    projected_14d_loss_inr: NonNegativeFloat
    projected_30d_loss_inr: NonNegativeFloat
    forecast_7d_low_inr: NonNegativeFloat
    forecast_7d_high_inr: NonNegativeFloat
    trend: Literal["accelerating", "steady", "easing"]


class RootCauseCorrelation(Contract):
    primary_correlator: Label
    sibling_drop_pts: dict[str, float]
    app_version_shift: Label | None = None


class SeasonalityProfile(Contract):
    weekend_volume_ratio: NonNegativeFloat
    weekend_sr_delta_pts: float
    weekly_cycle_strength: float = Field(ge=0, le=1)
    detected_spike_dates: list[date]


class BaselineMeta(Contract):
    method: Label
    valid_comparison_days: NonNegativeInt
    dispersion_sr: NonNegativeFloat
    ewma_sr: NonNegativeFloat
    adaptive_lower_sr: NonNegativeFloat
    adaptive_upper_sr: NonNegativeFloat


class AlertIntelligence(Contract):
    segment_dimensions: list[Literal["payment_method", "device", "state"]] | None = None
    confidence: ConfidenceScore
    forecast: RevenueForecast
    correlation: RootCauseCorrelation
    seasonality: SeasonalityProfile
    baseline_meta: BaselineMeta
    group_id: Label | None = None
    group_size: int = Field(default=1, ge=1)
    related_alert_ids: list[Label] = Field(default_factory=list)


class Alert(Contract):
    alert_id: Label
    rank: int
    status: Literal["open", "confirmed_leak", "false_alarm"]
    severity: Literal["P1", "P2", "P3"]
    slice: Label
    tags: list[Label]
    attempts: NonNegativeInt
    success_rate_before: Rate
    success_rate_after: Rate
    drop_pts: float
    drop_pct: float
    daily_loss_inr: NonNegativeFloat
    est_loss_min_inr: NonNegativeFloat
    est_loss_max_inr: NonNegativeFloat
    trigger: Label | None
    release_hint: Label | None
    leak_start_day: int
    detected_day: int
    leak_dates: list[date] = Field(min_length=3, max_length=3)
    adtributor_tree: list[Node]
    baseline_series: Baseline
    storewide_daily_series: list[Sales]
    slice_daily_series: list[SlicePoint]
    intelligence: AlertIntelligence | None = None

    @model_validator(mode="after")
    def validate_window(self):
        dimensions = self.intelligence.segment_dimensions if self.intelligence else None
        if dimensions is not None and (
            not dimensions or len(set(dimensions)) != len(dimensions) or len(dimensions) != len(self.tags)
        ):
            raise ValueError("Expected one distinct dimension per segment tag")
        if any((b - a).days != 1 for a, b in zip(self.leak_dates, self.leak_dates[1:])):
            raise ValueError("Expected three consecutive leak dates")
        if self.detected_day != self.leak_start_day + 2:
            raise ValueError("Expected detection on the third incident day")
        if self.est_loss_min_inr > self.est_loss_max_inr:
            raise ValueError("Invalid loss range")
        if not isclose(
            self.drop_pts,
            self.success_rate_after - self.success_rate_before,
            abs_tol=0.15,
        ):
            raise ValueError("Inconsistent percentage point change")
        if self.success_rate_before and not isclose(
            self.drop_pct, 100 * self.drop_pts / self.success_rate_before, abs_tol=0.51
        ):
            raise ValueError("Inconsistent relative change")
        return self


class Day(Contract):
    day: int
    daily_loss_inr: float
    cumulative_loss_inr: float
    saved_inr: float
    is_projected: bool


class Replay(Contract):
    alert_id: str
    silent_leak_day: Literal[3]
    basic_alert_day: Literal[21]
    daily_loss_inr: NonNegativeFloat
    saved_inr: float
    saved_pct: float
    days: list[Day] = Field(min_length=21, max_length=21)

    @model_validator(mode="after")
    def validate_projection(self):
        loss = self.daily_loss_inr
        for n, frame in enumerate(self.days, 1):
            if (
                frame.day != n
                or frame.is_projected != (n > 3)
                or not isclose(frame.daily_loss_inr, loss)
                or not isclose(frame.cumulative_loss_inr, n * loss)
                or not isclose(frame.saved_inr, max(0, n - 3) * loss)
            ):
                raise ValueError("Invalid replay frame")
        if not isclose(self.saved_inr, 18 * loss) or not isclose(
            self.saved_pct, 100 * 18 / 21 if loss else 0, abs_tol=0.5
        ):
            raise ValueError("Invalid savings")
        return self


class Validation(Contract):
    valid: bool
    row_count: NonNegativeInt
    pii_detected: bool
    stripped_columns: list[str]


class ScanResult(Contract):
    scan_id: str
    data_end: date
    validation: Validation
    alerts: list[Alert]
    zero_raw_data_retained: bool


class Feed(Contract):
    alerts: list[Alert]
    excluded_dates: list[date]
    zero_raw_data_retained: bool


class AlertRef(Contract):
    alert_id: str = Field(min_length=1)


class Feedback(AlertRef):
    verdict: Verdict


class FeedbackResult(Feedback):
    ranking_mode: Mode
    excluded_dates: list[date]
    alerts: list[Alert]


class Ticket(AlertRef):
    severity: str
    slice: str
    est_loss: str
    trigger: str | None
    body: str
    source: Literal["groq", "python_fallback"]
    latency_ms: NonNegativeInt


class PrivacyStatus(Contract):
    zero_raw_data_retained: bool
    raw_order_rows: NonNegativeInt
    pii_columns_stored: NonNegativeInt
    stored_tables: list[str]


class ErrorDetail(Contract):
    code: str
    message: str
    details: dict


class ErrorResponse(Contract):
    error: ErrorDetail

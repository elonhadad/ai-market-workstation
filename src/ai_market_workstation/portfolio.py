"""Portfolio intelligence foundation and analyzer for PI-1."""

from __future__ import annotations

from contextlib import nullcontext
from collections.abc import Iterable
from datetime import datetime

from ai_market_workstation.analysis import analyze_with_router
from ai_market_workstation.confidence import confidence_band
from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    trader_provider_label,
)
from ai_market_workstation.models import (
    AnalysisRequest,
    AnalysisResult,
    Freshness,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioRankingItem,
    PortfolioRankings,
    PortfolioSessionItem,
    PortfolioSessionSummary,
    Position,
    ProviderResult,
)
from ai_market_workstation.safety import assert_safe_response
from ai_market_workstation.session_validation import (
    latest_session_timestamp,
    validate_session_data,
)

PNL_SOURCE_BROKER = "broker_reported"
PNL_SOURCE_ESTIMATED = "estimated"
PNL_SOURCE_UNAVAILABLE = "unavailable"

DATA_QUALITY_WEIGHTS = {
    "unavailable_price": 45,
    "stale_price": 35,
    "stale_candles": 30,
    "timestamp_parse_failed": 30,
    "fallback_price": 25,
    "fallback_candles": 20,
    "provider_disagreement": 20,
    "active_session_uncertain": 18,
    "delayed_stale": 18,
    "missing_pnl": 15,
    "missing_market_value": 15,
    "cached_price": 12,
    "missing_news": 12,
    "historical_only_candles": 10,
    "missing_volume": 10,
    "delayed_price": 8,
    "missing_extended_hours": 8,
    "missing_premarket_comparison_close": 20,
    "uncertain_comparison_close_semantics": 8,
    "mixed_premarket_sources": 12,
}

STALE_DATA_WEIGHTS = {
    "stale_price": 40,
    "stale_candles": 35,
    "timestamp_parse_failed": 30,
    "active_session_uncertain": 25,
    "delayed_stale": 20,
}

SESSION_QUESTION_KINDS = frozenset(
    {
        PortfolioQuestionKind.PREMARKET,
        PortfolioQuestionKind.AFTER_HOURS,
        PortfolioQuestionKind.EXTENDED_HOURS,
    }
)


def analyze_portfolio_with_router(
    request: PortfolioAnalysisRequest,
    router,
    memory_store=None,
    *,
    now: datetime | None = None,
) -> PortfolioAnalysisResult:
    action_cache = getattr(router, "action_cache", None)
    context = action_cache() if callable(action_cache) else nullcontext(router)
    with context:
        return _analyze_portfolio_with_router(
            request,
            router,
            memory_store=memory_store,
            now=now,
        )


def _analyze_portfolio_with_router(
    request: PortfolioAnalysisRequest,
    router,
    memory_store=None,
    *,
    now: datetime | None = None,
) -> PortfolioAnalysisResult:
    """Analyze current portfolio positions using router data and symbol engine results."""

    positions_result = router.get_positions()
    if not positions_result.available or positions_result.data is None:
        return _unavailable_portfolio_result(request, positions_result)

    positions = tuple(positions_result.data)
    if not positions:
        return _no_positions_result(request, positions_result)

    analyses: list[AnalysisResult] = []
    assessments: list[PortfolioPositionAssessment] = []
    limitations: list[str] = list(positions_result.errors)

    for position in positions:
        analysis = analyze_with_router(
            AnalysisRequest(symbol=position.symbol, mode=request.mode, degraded=request.degraded),
            router,
            memory_store=memory_store,
        )
        analyses.append(analysis)
        assessment = _assessment_from_analysis(
            position,
            analysis,
            include_premarket_quality=request.kind is PortfolioQuestionKind.PREMARKET,
        )
        assessments.append(assessment)
        limitations.extend(assessment.limitations)

    assessment_tuple = tuple(assessments)
    rankings = build_portfolio_rankings(assessment_tuple)
    attention = rank_attention_first(assessment_tuple)
    session_summary = (
        build_portfolio_session_summary(assessment_tuple, request.kind, now=now)
        if request.kind in SESSION_QUESTION_KINDS
        else None
    )
    confidence = _portfolio_confidence(
        positions_result,
        assessment_tuple,
        request.kind,
        session_summary=session_summary,
    )
    biggest_risk = _first_positive_ranking(rankings.biggest_loss) or (attention[0] if attention else None)
    strongest = rankings.strongest_technical[0] if rankings.strongest_technical else None
    attention_first = attention[0] if attention else None
    sections = _portfolio_sections(
        assessments=assessment_tuple,
        rankings=rankings,
        attention=attention,
        confidence=confidence,
        positions_result=positions_result,
        limitations=tuple(_dedupe(limitations)),
    )
    assert_safe_response(sections)

    return PortfolioAnalysisResult(
        request=request,
        positions_provider=positions_result.provider,
        positions_freshness=positions_result.freshness,
        positions_timestamp=positions_result.timestamp,
        positions_available=True,
        assessments=assessment_tuple,
        rankings=rankings,
        confidence=confidence,
        summary=sections["Portfolio summary"],
        biggest_risk=biggest_risk,
        strongest_current_read=strongest,
        attention_first=attention_first,
        changed_latest_session="No stored prior portfolio snapshot is available; this read reports current-state rankings only.",
        limitations=tuple(_dedupe(limitations)),
        sections=sections,
        session_summary=session_summary,
    )


def build_portfolio_rankings(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> PortfolioRankings:
    items = tuple(assessments)
    return PortfolioRankings(
        biggest_loss=rank_biggest_loss(items, limit=limit),
        largest_position=rank_largest_market_value(items, limit=limit),
        closest_to_support=rank_closest_to_support(items, limit=limit),
        weakest_technical=rank_weakest_technical(items, limit=limit),
        strongest_technical=rank_strongest_technical(items, limit=limit),
        biggest_positive_contributor=rank_biggest_positive_contributor(items, limit=limit),
        biggest_negative_contributor=rank_biggest_negative_contributor(items, limit=limit),
        highest_data_quality_risk=rank_highest_data_quality_risk(items, limit=limit),
        stale_data_risk=rank_stale_data_risk(items, limit=limit),
    )


def build_portfolio_session_summary(
    assessments: Iterable[PortfolioPositionAssessment],
    requested_kind: PortfolioQuestionKind,
    *,
    now: datetime | None = None,
) -> PortfolioSessionSummary:
    """Aggregate typed per-symbol session fields and covered premarket movement."""

    assessment_tuple = tuple(assessments)
    items: list[PortfolioSessionItem] = []
    activity_symbols: list[str] = []
    abnormal_symbols: list[str] = []
    limitations: list[str] = []
    observed_dates: list[str] = []
    session_started: bool | None = None
    requested_market_date_et: str | None = None
    current_date_positions_count = 0

    for assessment in assessment_tuple:
        analysis = assessment.analysis
        extended_hours = analysis.extended_hours if analysis else None
        if extended_hours is None:
            limitations.append(f"{assessment.symbol}: extended-hours summary unavailable.")
            continue

        candles = (
            analysis.data_status.candles.data
            if analysis.data_status.candles is not None
            else None
        )
        observed_timestamp = (
            extended_hours.premarket_price_timestamp
            if requested_kind is PortfolioQuestionKind.PREMARKET
            else latest_session_timestamp(candles, requested_kind)
        )
        validation = validate_session_data(
            observed_timestamp,
            requested_kind,
            now=now,
        )
        requested_market_date_et = validation.requested_market_date_et
        session_started = validation.session_started
        if validation.observed_market_date_et is not None:
            observed_dates.append(validation.observed_market_date_et)
        if validation.usable:
            current_date_positions_count += 1
        else:
            limitations.append(f"{assessment.symbol}: {validation.reason}")

        item = PortfolioSessionItem(
            symbol=assessment.symbol,
            premarket_detected=(
                extended_hours.premarket_detected and validation.usable
                if requested_kind is PortfolioQuestionKind.PREMARKET
                else (
                    extended_hours.premarket_detected and validation.usable
                    if requested_kind is PortfolioQuestionKind.EXTENDED_HOURS
                    else extended_hours.premarket_detected
                )
            ),
            after_hours_detected=(
                extended_hours.after_hours_detected and validation.usable
                if requested_kind is PortfolioQuestionKind.AFTER_HOURS
                else (
                    extended_hours.after_hours_detected and validation.usable
                    if requested_kind is PortfolioQuestionKind.EXTENDED_HOURS
                    else extended_hours.after_hours_detected
                )
            ),
            regular_detected=extended_hours.regular_detected and validation.usable,
            overnight_gap_pct=extended_hours.overnight_gap_pct,
            overnight_support=extended_hours.overnight_support,
            overnight_resistance=extended_hours.overnight_resistance,
            abnormal_move=extended_hours.abnormal_move,
            note=extended_hours.note,
            prior_session_comparison_close=assessment.prior_session_comparison_close,
            prior_session_comparison_close_source=assessment.prior_session_comparison_close_source,
            prior_session_comparison_close_semantics=assessment.prior_session_comparison_close_semantics,
            premarket_price=assessment.premarket_price,
            premarket_price_timestamp=assessment.premarket_price_timestamp,
            premarket_change_pct=assessment.premarket_change_pct,
            observed_market_date_et=validation.observed_market_date_et,
            session_date_valid=validation.usable,
            session_validation_reason=validation.reason,
        )
        items.append(item)
        if validation.usable and _item_has_requested_session_activity(item, requested_kind):
            activity_symbols.append(item.symbol)
        if validation.usable and item.abnormal_move:
            abnormal_symbols.append(item.symbol)
        if (
            requested_kind is PortfolioQuestionKind.PREMARKET
            and validation.usable
            and item.premarket_detected
        ):
            if item.prior_session_comparison_close is None:
                limitations.append(
                    f"{item.symbol}: prior-session comparison close unavailable; "
                    "premarket movement unavailable."
                )
            elif item.premarket_change_pct is None:
                limitations.append(f"{item.symbol}: premarket movement unavailable.")

    assessments_by_symbol = {assessment.symbol: assessment for assessment in assessment_tuple}
    eligible = tuple(
        item
        for item in items
        if item.premarket_detected
        and item.session_date_valid is True
        and item.premarket_change_pct is not None
        and item.prior_session_comparison_close is not None
        and item.prior_session_comparison_close > 0
        and item.premarket_price is not None
        and item.premarket_price > 0
        and assessments_by_symbol[item.symbol].quantity != 0
    )
    positive = tuple(
        item
        for item in eligible
        if item.premarket_change_pct is not None and item.premarket_change_pct > 0
    )
    negative = tuple(
        item
        for item in eligible
        if item.premarket_change_pct is not None and item.premarket_change_pct < 0
    )
    biggest_gainer = max(positive, key=lambda item: item.premarket_change_pct or 0.0, default=None)
    biggest_loser = min(negative, key=lambda item: item.premarket_change_pct or 0.0, default=None)
    weighted_move = _weighted_premarket_move(eligible, assessments_by_symbol)
    available_market_value = sum(
        abs(assessment.market_value)
        for assessment in assessment_tuple
        if assessment.market_value is not None
    )
    covered_market_value = sum(
        abs(assessment.market_value)
        for item in eligible
        if (assessment := assessments_by_symbol[item.symbol]).market_value is not None
    )
    market_value_coverage = (
        (covered_market_value / available_market_value) * 100 if available_market_value > 0 else None
    )

    return PortfolioSessionSummary(
        requested_session=requested_kind.value,
        holdings_total=len(assessment_tuple),
        summaries_available=len(items),
        activity_symbols=tuple(activity_symbols),
        abnormal_symbols=tuple(abnormal_symbols),
        items=tuple(items),
        limitations=tuple(_dedupe(limitations)),
        biggest_premarket_gainer=biggest_gainer,
        biggest_premarket_loser=biggest_loser,
        weighted_premarket_move_pct=weighted_move,
        weighted_positions_count=len(eligible),
        weighted_market_value_coverage_pct=market_value_coverage,
        requested_market_date_et=requested_market_date_et,
        latest_observed_market_date_et=max(observed_dates) if observed_dates else None,
        session_started=session_started,
        current_date_positions_count=current_date_positions_count,
    )


def _weighted_premarket_move(
    items: tuple[PortfolioSessionItem, ...],
    assessments_by_symbol: dict[str, PortfolioPositionAssessment],
) -> float | None:
    weighted_total = 0.0
    gross_notional = 0.0
    for item in items:
        assessment = assessments_by_symbol[item.symbol]
        comparison_close = item.prior_session_comparison_close
        change_pct = item.premarket_change_pct
        if (
            assessment.quantity == 0
            or comparison_close is None
            or comparison_close <= 0
            or change_pct is None
        ):
            continue
        comparison_notional = abs(assessment.quantity) * comparison_close
        direction = 1.0 if assessment.quantity > 0 else -1.0
        weighted_total += comparison_notional * direction * change_pct
        gross_notional += comparison_notional
    return weighted_total / gross_notional if gross_notional > 0 else None


def _item_has_requested_session_activity(
    item: PortfolioSessionItem,
    requested_kind: PortfolioQuestionKind,
) -> bool:
    if requested_kind is PortfolioQuestionKind.PREMARKET:
        return item.premarket_detected
    if requested_kind is PortfolioQuestionKind.AFTER_HOURS:
        return item.after_hours_detected
    return item.premarket_detected or item.after_hours_detected


def _first_positive_ranking(items: tuple[PortfolioRankingItem, ...]) -> PortfolioRankingItem | None:
    for item in items:
        if item.score > 0:
            return item
    return None


def rank_biggest_loss(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_loss_item(assessment, label="largest reported damage") for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_largest_market_value(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_market_value_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_closest_to_support(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_support_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_weakest_technical(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_weak_technical_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_strongest_technical(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_strong_technical_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_biggest_positive_contributor(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_positive_contributor_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_biggest_negative_contributor(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_loss_item(assessment, label="largest reported negative contributor") for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_highest_data_quality_risk(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_data_quality_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_stale_data_risk(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_stale_data_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_attention_first(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_attention_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def attention_first_score(assessment: PortfolioPositionAssessment) -> float:
    return _attention_components(assessment)[0]


def distance_to_support_pct(assessment: PortfolioPositionAssessment) -> float | None:
    if assessment.distance_to_support_pct is not None:
        return assessment.distance_to_support_pct
    if not assessment.latest_price or not assessment.support:
        return None
    if assessment.latest_price <= 0 or assessment.support <= 0:
        return None
    return ((assessment.latest_price - assessment.support) / assessment.latest_price) * 100


def data_quality_risk_score(assessment: PortfolioPositionAssessment) -> float:
    flags = set(assessment.data_quality_flags)
    if assessment.freshness is Freshness.STALE_CACHE:
        flags.add("stale_price")
    elif assessment.freshness is Freshness.DELAYED:
        flags.add("delayed_price")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        flags.add("historical_only_candles")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        flags.add("unavailable_price")
    if assessment.pnl is None:
        flags.add("missing_pnl")
    if assessment.market_value is None:
        flags.add("missing_market_value")
    return float(sum(DATA_QUALITY_WEIGHTS.get(flag, 5) for flag in sorted(flags)))


def stale_data_risk_score(assessment: PortfolioPositionAssessment) -> float:
    flags = set(assessment.data_quality_flags)
    if assessment.freshness is Freshness.STALE_CACHE:
        flags.add("stale_price")
    return float(sum(STALE_DATA_WEIGHTS.get(flag, 0) for flag in sorted(flags)))


def _unavailable_portfolio_result(
    request: PortfolioAnalysisRequest,
    positions_result: ProviderResult[list[Position]],
) -> PortfolioAnalysisResult:
    limitations = tuple(positions_result.errors or ("Portfolio context is unavailable; no held-position rankings were inferred.",))
    confidence = PortfolioConfidenceBreakdown(
        final_score=20,
        band=confidence_band(20),
        data=20,
        portfolio=0,
        technical=0,
        freshness=0,
        coverage=0,
        caps_applied=("portfolio_unavailable",),
        penalties_applied=("missing_portfolio:-60",),
        reason="Portfolio rankings are unavailable because live portfolio data did not return positions.",
    )
    sections = {
        "Portfolio summary": "Portfolio context is unavailable; no held-position rankings were inferred.",
        "Data quality and limitations": "; ".join(limitations),
        "Confidence": f"{confidence.final_score}% - {confidence.band}. {confidence.reason}",
        "Advisory note": "This is advisory portfolio risk analysis, not an instruction to trade.",
    }
    assert_safe_response(sections)
    return PortfolioAnalysisResult(
        request=request,
        positions_provider=positions_result.provider,
        positions_freshness=positions_result.freshness,
        positions_timestamp=positions_result.timestamp,
        positions_available=False,
        assessments=(),
        rankings=None,
        confidence=confidence,
        summary=sections["Portfolio summary"],
        biggest_risk=None,
        strongest_current_read=None,
        attention_first=None,
        changed_latest_session="No stored prior portfolio snapshot is available.",
        limitations=limitations,
        sections=sections,
    )


def _no_positions_result(
    request: PortfolioAnalysisRequest,
    positions_result: ProviderResult[list[Position]],
) -> PortfolioAnalysisResult:
    confidence = PortfolioConfidenceBreakdown(
        final_score=70,
        band=confidence_band(70),
        data=80,
        portfolio=80,
        technical=0,
        freshness=_freshness_score(positions_result.freshness),
        coverage=100,
        caps_applied=("no_positions:70",),
        reason="Live portfolio data returned no positions, so no held-position risks were ranked.",
    )
    sections = {
        "Portfolio summary": "No positions were returned by live portfolio data; no held-position risks were ranked.",
        "Rankings": "No rankings are available because there are no returned holdings.",
        "Confidence": f"{confidence.final_score}% - {confidence.band}. {confidence.reason}",
        "Advisory note": "This is advisory portfolio risk analysis, not an instruction to trade.",
    }
    assert_safe_response(sections)
    return PortfolioAnalysisResult(
        request=request,
        positions_provider=positions_result.provider,
        positions_freshness=positions_result.freshness,
        positions_timestamp=positions_result.timestamp,
        positions_available=True,
        assessments=(),
        rankings=None,
        confidence=confidence,
        summary=sections["Portfolio summary"],
        biggest_risk=None,
        strongest_current_read=None,
        attention_first=None,
        changed_latest_session="No stored prior portfolio snapshot is available.",
        limitations=(),
        sections=sections,
    )


def _assessment_from_analysis(
    position: Position,
    analysis: AnalysisResult,
    *,
    include_premarket_quality: bool,
) -> PortfolioPositionAssessment:
    has_provider_value = abs(position.market_value) > 0.005 or abs(position.unrealized_pnl) > 0.005
    market_value = position.market_value if abs(position.market_value) > 0.005 else None
    pnl = position.unrealized_pnl if has_provider_value else None
    pnl_pct = position.unrealized_pnl_pct if has_provider_value else None
    pnl_source = PNL_SOURCE_BROKER if has_provider_value else PNL_SOURCE_UNAVAILABLE
    concentration_pct = position.concentration_pct if position.concentration_pct else None

    technical = analysis.technical
    latest_price = _latest_price(analysis)
    support = technical.support if technical else None
    resistance = technical.resistance if technical else None
    distance = _distance_from_values(latest_price, support)
    flags = _data_quality_flags(
        analysis,
        market_value=market_value,
        pnl=pnl,
        include_premarket_quality=include_premarket_quality,
    )
    limitations = _assessment_limitations(
        analysis,
        market_value=market_value,
        pnl=pnl,
        concentration_pct=concentration_pct,
        include_premarket_quality=include_premarket_quality,
    )
    extended_hours = analysis.extended_hours
    quote = analysis.data_status.price.data

    return PortfolioPositionAssessment(
        symbol=position.symbol,
        quantity=position.quantity,
        market_value=market_value,
        pnl=pnl,
        pnl_pct=pnl_pct,
        pnl_source=pnl_source,
        concentration_pct=concentration_pct,
        correlation_cluster=position.correlation_cluster,
        latest_price=latest_price,
        support=support,
        resistance=resistance,
        distance_to_support_pct=distance,
        technical_score=analysis.confidence.technical,
        technical_trend=technical.trend if technical else None,
        confidence_score=analysis.confidence.final_score,
        confidence_band=analysis.confidence.band,
        freshness=analysis.data_status.price.freshness,
        data_quality_flags=flags,
        limitations=limitations,
        analysis=analysis,
        prior_session_comparison_close=(
            extended_hours.prior_session_comparison_close if extended_hours else None
        ),
        prior_session_comparison_close_source=(
            quote.prior_session_comparison_close_source if quote else None
        ),
        prior_session_comparison_close_semantics=(
            quote.prior_session_comparison_close_semantics if quote else None
        ),
        premarket_price=extended_hours.premarket_price if extended_hours else None,
        premarket_price_timestamp=extended_hours.premarket_price_timestamp if extended_hours else None,
        premarket_change_pct=extended_hours.premarket_change_pct if extended_hours else None,
    )


def _portfolio_confidence(
    positions_result: ProviderResult[list[Position]],
    assessments: tuple[PortfolioPositionAssessment, ...],
    requested_kind: PortfolioQuestionKind,
    *,
    session_summary: PortfolioSessionSummary | None = None,
) -> PortfolioConfidenceBreakdown:
    if not assessments:
        return PortfolioConfidenceBreakdown(
            final_score=70,
            band=confidence_band(70),
            data=80,
            portfolio=80,
            technical=0,
            freshness=_freshness_score(positions_result.freshness),
            coverage=100,
            caps_applied=("no_positions:70",),
            reason="No held-position analysis was required because no positions were returned.",
        )

    scores = sorted(assessment.confidence_score for assessment in assessments)
    base = scores[len(scores) // 2]
    max_data_risk = max(data_quality_risk_score(assessment) for assessment in assessments)
    max_stale_risk = max(stale_data_risk_score(assessment) for assessment in assessments)
    missing_pnl = sum(1 for assessment in assessments if assessment.pnl is None)
    missing_support = sum(1 for assessment in assessments if assessment.support is None)
    penalties: list[str] = []
    caps: list[str] = []

    final = base
    if max_data_risk:
        penalty = min(20, int(max_data_risk // 10))
        final -= penalty
        if penalty:
            penalties.append(f"data_quality_risk:-{penalty}")
    if missing_pnl == len(assessments):
        caps.append("all_pnl_unavailable:65")
    elif missing_pnl:
        final -= 4
        penalties.append("some_pnl_unavailable:-4")
    if missing_support == len(assessments):
        caps.append("all_support_unavailable:65")
    elif missing_support:
        final -= 4
        penalties.append("some_support_unavailable:-4")
    if max_stale_risk:
        caps.append("stale_data_in_portfolio:75")
    movement_available = (
        session_summary.weighted_positions_count
        if session_summary is not None
        else sum(
            1
            for assessment in assessments
            if assessment.premarket_change_pct is not None
        )
    )
    if requested_kind is PortfolioQuestionKind.PREMARKET:
        if movement_available == 0:
            caps.append("premarket_movement_unavailable:45")
            penalties.append("all_premarket_movement_unavailable:-10")
            final -= 10
        elif movement_available < len(assessments):
            penalties.append("partial_premarket_movement_coverage:-4")
            final -= 4

    if positions_result.freshness is Freshness.STALE_CACHE:
        caps.append("portfolio_snapshot_stale:70")
    elif positions_result.freshness is Freshness.UNAVAILABLE:
        caps.append("portfolio_snapshot_unavailable:40")

    for cap in caps:
        final = min(final, int(cap.rsplit(":", 1)[1]))

    final = max(0, min(100, final))
    technical_values = [assessment.technical_score for assessment in assessments if assessment.technical_score is not None]
    data_score = max(0, min(100, int(100 - min(60, max_data_risk))))
    freshness_score = max(0, min(100, int(100 - min(70, max_stale_risk))))
    if requested_kind is PortfolioQuestionKind.PREMARKET:
        coverage = int((movement_available / len(assessments)) * 100)
        reason = (
            "Portfolio confidence aggregates per-position confidence and premarket movement coverage, "
            "with caps for missing or stale inputs."
        )
    else:
        coverage = int(((len(assessments) - missing_pnl) / len(assessments)) * 100)
        reason = "Portfolio confidence aggregates per-position confidence and is capped by missing or stale ranking inputs."
    return PortfolioConfidenceBreakdown(
        final_score=final,
        band=confidence_band(final),
        data=data_score,
        portfolio=_freshness_score(positions_result.freshness),
        technical=int(sum(technical_values) / len(technical_values)) if technical_values else 0,
        freshness=freshness_score,
        coverage=coverage,
        caps_applied=tuple(caps),
        penalties_applied=tuple(penalties),
        reason=reason,
    )


def _portfolio_sections(
    *,
    assessments: tuple[PortfolioPositionAssessment, ...],
    rankings: PortfolioRankings,
    attention: tuple[PortfolioRankingItem, ...],
    confidence: PortfolioConfidenceBreakdown,
    positions_result: ProviderResult[list[Position]],
    limitations: tuple[str, ...],
) -> dict[str, str]:
    biggest_risk = attention[0] if attention else None
    strongest = rankings.strongest_technical[0] if rankings.strongest_technical else None
    negative = rankings.biggest_negative_contributor[0] if rankings.biggest_negative_contributor else None
    positive = rankings.biggest_positive_contributor[0] if rankings.biggest_positive_contributor else None
    closest = rankings.closest_to_support[0] if rankings.closest_to_support else None
    stale = rankings.stale_data_risk[0] if rankings.stale_data_risk else None

    summary = (
        f"{len(assessments)} held positions were ranked using broker portfolio rows and existing symbol analysis. "
        "This read reports current-state evidence rankings only; no stored prior portfolio snapshot is available."
    )
    sections = {
        "Portfolio summary": summary,
        "Biggest risk": _describe_optional_item(biggest_risk),
        "Attention first": _describe_optional_item(attention[0] if attention else None),
        "Strongest current read": _describe_optional_item(strongest),
        "What changed / latest session context": (
            "No stored prior portfolio snapshot is available; this read cannot make a true yesterday-versus-today comparison."
        ),
        "Rankings": _rankings_section(negative=negative, positive=positive, closest=closest, stale=stale),
        "Per-position table": _positions_table(assessments),
        "Data quality and limitations": _limitations_section(positions_result, limitations),
        "Confidence": _confidence_section(confidence),
        "Advisory note": "This is advisory portfolio risk analysis, not an instruction to trade.",
    }
    return sections


def _describe_optional_item(item: PortfolioRankingItem | None) -> str:
    if item is None:
        return "Unavailable because the required ranking inputs were not available."
    evidence = " ".join(item.evidence[:3])
    limitations = " Limitations: " + _join_sentences(item.limitations) + "." if item.limitations else ""
    return f"{item.symbol}: {item.label}, score {item.score:.2f}. {evidence}{limitations} This is an evidence ranking, not an instruction to trade."


def _rankings_section(
    *,
    negative: PortfolioRankingItem | None,
    positive: PortfolioRankingItem | None,
    closest: PortfolioRankingItem | None,
    stale: PortfolioRankingItem | None,
) -> str:
    lines = []
    if negative and negative.score > 0:
        lines.append(f"Largest reported negative contributor: {negative.symbol} ({negative.score:.2f}).")
    else:
        lines.append("No reported negative contributor is confirmed from available PnL.")
    if positive and positive.score > 0:
        lines.append(f"Largest reported positive contributor: {positive.symbol} ({positive.score:.2f}).")
    else:
        lines.append("No reported positive contributor is confirmed from available PnL.")
    if closest:
        lines.append(f"Closest to modeled support: {closest.symbol} ({closest.score:.2f}).")
    if stale and stale.score > 0:
        lines.append(f"Highest stale-data risk: {stale.symbol} ({stale.score:.2f}).")
    if not lines:
        return "No rankings are available because required inputs were unavailable."
    lines.append("These are evidence rankings, not instructions to trade.")
    return " ".join(lines)


def _positions_table(assessments: tuple[PortfolioPositionAssessment, ...]) -> str:
    lines = ["Symbol | PnL | PnL source | Market value | Support distance | Technical | Data quality"]
    for assessment in assessments:
        distance = distance_to_support_pct(assessment)
        distance_text = "unavailable" if distance is None else f"{distance:+.1f}%"
        pnl_text = "unavailable" if assessment.pnl is None else _money(assessment.pnl)
        market_value_text = "unavailable" if assessment.market_value is None else f"{assessment.market_value:.2f}"
        technical_text = (
            "unavailable"
            if assessment.technical_score is None
            else f"{assessment.technical_trend or 'unknown'} {assessment.technical_score}/100"
        )
        data_quality = ",".join(assessment.data_quality_flags) if assessment.data_quality_flags else assessment.freshness.value
        lines.append(
            f"{assessment.symbol} | {pnl_text} | {_pnl_source_label(assessment.pnl_source)} | "
            f"{market_value_text} | {distance_text} | {technical_text} | {data_quality}"
        )
    return "\n".join(lines)


def _limitations_section(
    positions_result: ProviderResult[list[Position]],
    limitations: tuple[str, ...],
) -> str:
    lines = [
        f"Portfolio data source: {trader_provider_label(positions_result.provider)}.",
        f"Portfolio freshness: {positions_result.freshness.value.replace('_', ' ')}.",
    ]
    if limitations:
        lines.append("Limitations: " + _join_sentences(_dedupe(limitations)) + ".")
    else:
        lines.append("No major portfolio-level limitations were detected.")
    return " ".join(lines)


def _confidence_section(confidence: PortfolioConfidenceBreakdown) -> str:
    parts = [
        format_read_quality(
            confidence.final_score,
            confidence.band,
            confidence.caps_applied,
            context="Use this as a portfolio triage read, not a standalone decision.",
        ),
        confidence.reason,
        f"Data {confidence.data}%, portfolio {confidence.portfolio}%, technical {confidence.technical}%, freshness {confidence.freshness}%, coverage {confidence.coverage}%.",
    ]
    if confidence.penalties_applied:
        pressure = compress_trader_limitations(confidence.penalties_applied)
        if pressure:
            parts.append("Other pressure on confidence: " + "; ".join(pressure) + ".")
    return " ".join(parts)


def _latest_price(analysis: AnalysisResult) -> float | None:
    quote = analysis.data_status.price.data
    if quote:
        return quote.last
    if analysis.technical and analysis.technical.latest_close is not None:
        return analysis.technical.latest_close
    return None


def _distance_from_values(latest_price: float | None, support: float | None) -> float | None:
    if latest_price is None or support is None or latest_price <= 0 or support <= 0:
        return None
    return ((latest_price - support) / latest_price) * 100


def _data_quality_flags(
    analysis: AnalysisResult,
    *,
    market_value: float | None,
    pnl: float | None,
    include_premarket_quality: bool,
) -> tuple[str, ...]:
    flags: list[str] = []
    data_status = analysis.data_status
    price = data_status.price
    candles = data_status.candles
    news = data_status.news

    if not price.available:
        flags.append("unavailable_price")
    if price.is_fallback:
        flags.append("fallback_price")
    if price.cached:
        flags.append("cached_price")
    if price.freshness is Freshness.STALE_CACHE:
        flags.append("stale_price")
    elif price.freshness is Freshness.DELAYED:
        flags.append("delayed_price")
    elif price.freshness is Freshness.HISTORICAL_ONLY:
        flags.append("historical_only_candles")
    if candles and candles.is_fallback:
        flags.append("fallback_candles")
    if candles and candles.cached:
        flags.append("cached_candles")
    if not news.available:
        flags.append("missing_news")
    if not data_status.volume_reliable:
        flags.append("missing_volume")
    if not data_status.extended_hours_available:
        flags.append("missing_extended_hours")
    extended_hours = analysis.extended_hours
    quote = data_status.price.data
    if include_premarket_quality and extended_hours and extended_hours.premarket_detected:
        if extended_hours.prior_session_comparison_close is None:
            flags.append("missing_premarket_comparison_close")
        if quote and quote.prior_session_comparison_close_semantics in {
            "delayed_close_adjustment_semantics_uncertain",
            "provider_previous_close_adjustment_semantics_unspecified",
        }:
            flags.append("uncertain_comparison_close_semantics")
        if candles and candles.provider != price.provider:
            flags.append("mixed_premarket_sources")
    if market_value is None:
        flags.append("missing_market_value")
    if pnl is None:
        flags.append("missing_pnl")
    for limitation in data_status.limitations:
        lowered = limitation.lower()
        if "latest candle" in lowered and "old" in lowered:
            flags.append("stale_candles")
        if "timestamp could not be parsed" in lowered:
            flags.append("timestamp_parse_failed")
        if "active-session data freshness is uncertain" in lowered:
            flags.append("active_session_uncertain")
    return tuple(_dedupe(flags))


def _assessment_limitations(
    analysis: AnalysisResult,
    *,
    market_value: float | None,
    pnl: float | None,
    concentration_pct: float | None,
    include_premarket_quality: bool,
) -> tuple[str, ...]:
    limitations = list(analysis.data_status.limitations)
    if include_premarket_quality and analysis.extended_hours and analysis.extended_hours.premarket_detected:
        quote_result = analysis.data_status.price
        quote = quote_result.data
        candles = analysis.data_status.candles
        if analysis.extended_hours.prior_session_comparison_close is None:
            limitations.append(
                "Prior-session comparison close is unavailable; premarket movement is unavailable."
            )
        elif quote:
            source = quote.prior_session_comparison_close_source
            semantics = quote.prior_session_comparison_close_semantics
            if source and source.source == "ibkr_tick_close" and source.actual_market_data_type is None:
                limitations.append(
                    "Actual IBKR market-data type for the prior-session comparison close is unavailable."
                )
            if semantics == "delayed_close_adjustment_semantics_uncertain":
                limitations.append(
                    "Prior-session comparison close adjustment semantics are uncertain for delayed IBKR data."
                )
            elif semantics == "provider_previous_close_adjustment_semantics_unspecified":
                limitations.append(
                    "Prior-session comparison close adjustment semantics are unspecified by the data source."
                )
            if candles and candles.available and candles.provider != quote_result.provider:
                limitations.append(
                    "Prior-session comparison close and premarket candles come from different data sources "
                    f"({trader_provider_label(quote_result.provider)}/{trader_provider_label(candles.provider)})."
                )
    if market_value is None:
        limitations.append("Market value is unavailable; it was not treated as zero.")
    if pnl is None:
        limitations.append("Broker-reported PnL is unavailable; it was not treated as zero.")
    if concentration_pct is None:
        limitations.append("Concentration is unavailable.")
    if analysis.position and not analysis.position.correlation_cluster:
        limitations.append("Correlation cluster is unavailable.")
    return tuple(_dedupe(limitations))


def _freshness_score(freshness: Freshness) -> int:
    if freshness is Freshness.REALTIME:
        return 95
    if freshness is Freshness.DELAYED:
        return 78
    if freshness is Freshness.RECENT_CACHE:
        return 72
    if freshness is Freshness.STALE_CACHE:
        return 55
    if freshness is Freshness.HISTORICAL_ONLY:
        return 50
    return 20


def _loss_item(assessment: PortfolioPositionAssessment, *, label: str) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.pnl is None:
        score = -1.0
        limitations.append("Broker-reported or estimated PnL is unavailable; missing PnL was not treated as zero.")
        evidence.append("PnL: unavailable.")
    else:
        score = max(0.0, -assessment.pnl)
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by reported negative PnL, with missing PnL limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="negative_pnl_desc",
        limitations=tuple(limitations),
    )


def _market_value_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.market_value is None:
        score = -1.0
        limitations.append("Market value is unavailable; missing market value was not treated as zero.")
        evidence.append("Market value: unavailable.")
    else:
        score = max(0.0, assessment.market_value)
        evidence.append(f"Market value: {_money(assessment.market_value)}.")
    label = "largest reported market value"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by broker-reported market value, with missing values limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="market_value_desc",
        limitations=tuple(limitations),
    )


def _support_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    distance = distance_to_support_pct(assessment)
    if distance is None:
        score = -1.0
        limitations.append("Support distance is unavailable because price or modeled support is missing.")
        evidence.append("Support distance: unavailable.")
    elif distance < 0:
        score = 200.0 + abs(distance)
        evidence.append(f"Price is {_pct(abs(distance))} below modeled support.")
    else:
        score = max(0.0, 100.0 - min(distance, 100.0))
        evidence.append(f"Price is {_pct(distance)} above modeled support.")
    if assessment.latest_price is not None:
        evidence.append(f"Latest available price: {assessment.latest_price:.2f}.")
    if assessment.support is not None:
        evidence.append(f"Modeled support: {assessment.support:.2f}.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "closest to modeled support"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by distance from latest available price to modeled support",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="support_distance_asc",
        limitations=tuple(limitations),
    )


def _weak_technical_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = _technical_weakness_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _technical_evidence(assessment)
    if assessment.technical_score is None:
        limitations.append("Technical score is unavailable; weakness ranking is partial.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "weakest current technical picture"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by trend, technical score, support proximity, PnL pressure, and data quality",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="technical_weakness_desc",
        limitations=tuple(limitations),
    )


def _strong_technical_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = _technical_strength_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _technical_evidence(assessment)
    if assessment.technical_score is None:
        limitations.append("Technical score is unavailable; strength ranking is partial.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "strongest current technical read"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by technical score, trend, support cushion, PnL contribution, and data quality",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="technical_strength_desc",
        limitations=tuple(limitations),
    )


def _positive_contributor_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.pnl is None:
        score = -1.0
        limitations.append("Broker-reported or estimated PnL is unavailable; contribution cannot be confirmed.")
        evidence.append("PnL: unavailable.")
    else:
        score = max(0.0, assessment.pnl)
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    label = "largest reported positive contributor"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by positive reported PnL, with missing PnL limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="positive_pnl_desc",
        limitations=tuple(limitations),
    )


def _data_quality_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = data_quality_risk_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _data_quality_evidence(assessment)
    if not evidence:
        evidence.append("No major data-quality flags.")
    label = "highest data-quality risk"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by stale, delayed, fallback, missing-field, and provider-quality flags",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="data_quality_risk_desc",
        limitations=tuple(limitations),
    )


def _stale_data_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = stale_data_risk_score(assessment)
    limitations = list(assessment.limitations)
    evidence = [f"Stale-data flag: {flag.replace('_', ' ')}." for flag in sorted(assessment.data_quality_flags) if flag in STALE_DATA_WEIGHTS]
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
    if not evidence:
        evidence.append("No stale-data flags.")
    label = "stale-data risk"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by stale price, stale candle, timestamp, and active-session freshness flags",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="stale_data_risk_desc",
        limitations=tuple(limitations),
    )


def _attention_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score, included, omitted, component_evidence = _attention_components(assessment)
    limitations = list(assessment.limitations)
    limitations.extend(f"Omitted {component} from attention score." for component in omitted)
    evidence = list(component_evidence)
    evidence.append("Included components: " + ", ".join(included) + ".")
    if omitted:
        evidence.append("Omitted components: " + ", ".join(omitted) + ".")
    label = "review priority"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "weighted support proximity, negative contribution, technical weakness, data quality, and concentration when available",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="attention_first_weighted_desc",
        limitations=tuple(limitations),
    )


def _attention_components(assessment: PortfolioPositionAssessment) -> tuple[float, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    components: list[tuple[str, float, float, str]] = []
    omitted: list[str] = []

    support_risk = _support_proximity_risk(assessment)
    if support_risk is None:
        omitted.append("support proximity")
    else:
        components.append(("support proximity", 0.30, support_risk, f"Support proximity risk: {support_risk:.1f}/100."))

    if assessment.pnl is None:
        omitted.append("negative contribution")
    else:
        pnl_risk = max(0.0, min(100.0, -assessment.pnl_pct if assessment.pnl_pct is not None and assessment.pnl < 0 else 0.0))
        components.append(("negative contribution", 0.25, pnl_risk, f"Negative contribution risk: {pnl_risk:.1f}/100."))

    if assessment.technical_score is None and not assessment.technical_trend:
        omitted.append("technical weakness")
    else:
        tech_risk = _technical_weakness_score(assessment)
        components.append(("technical weakness", 0.20, tech_risk, f"Technical weakness risk: {tech_risk:.1f}/100."))

    data_risk = min(100.0, data_quality_risk_score(assessment))
    components.append(("data quality", 0.15, data_risk, f"Data-quality risk: {data_risk:.1f}/100."))

    if assessment.concentration_pct is None:
        omitted.append("concentration")
    else:
        concentration_risk = max(0.0, min(100.0, assessment.concentration_pct))
        components.append(("concentration", 0.10, concentration_risk, f"Concentration risk: {concentration_risk:.1f}/100."))

    if not components:
        return 0.0, (), tuple(omitted), ()

    total_weight = sum(weight for _, weight, _, _ in components)
    score = sum(weight * value for _, weight, value, _ in components) / total_weight
    included = tuple(name for name, _, _, _ in components)
    evidence = tuple(text for _, _, _, text in components)
    return round(score, 4), included, tuple(omitted), evidence


def _technical_strength_score(assessment: PortfolioPositionAssessment) -> float:
    score = float(assessment.technical_score if assessment.technical_score is not None else 40)
    trend = (assessment.technical_trend or "").lower()
    if trend == "up":
        score += 12
    elif trend == "down":
        score -= 18
    elif trend in {"mixed", "sideways"}:
        score -= 4

    distance = distance_to_support_pct(assessment)
    if distance is not None:
        if distance < 0:
            score -= 20
        else:
            score += min(8.0, distance / 2)
    if assessment.pnl_pct is not None:
        score += max(-8.0, min(8.0, assessment.pnl_pct / 4))
    score -= min(25.0, data_quality_risk_score(assessment) / 4)
    return round(max(0.0, min(100.0, score)), 4)


def _technical_weakness_score(assessment: PortfolioPositionAssessment) -> float:
    tech = float(assessment.technical_score if assessment.technical_score is not None else 50)
    score = 100.0 - tech
    trend = (assessment.technical_trend or "").lower()
    if trend == "down":
        score += 25
    elif trend in {"mixed", "sideways"}:
        score += 10
    elif trend == "up":
        score -= 8

    support_risk = _support_proximity_risk(assessment)
    if support_risk is not None:
        score += support_risk * 0.25
    if assessment.pnl_pct is not None and assessment.pnl is not None and assessment.pnl < 0:
        score += min(15.0, abs(assessment.pnl_pct) / 2)
    score += min(20.0, data_quality_risk_score(assessment) / 5)
    return round(max(0.0, min(100.0, score)), 4)


def _support_proximity_risk(assessment: PortfolioPositionAssessment) -> float | None:
    distance = distance_to_support_pct(assessment)
    if distance is None:
        return None
    if distance < 0:
        return 100.0
    if distance <= 2:
        return 85.0
    if distance <= 5:
        return 65.0
    if distance <= 10:
        return 35.0
    return 10.0


def _technical_evidence(assessment: PortfolioPositionAssessment) -> list[str]:
    evidence: list[str] = []
    if assessment.technical_score is not None:
        evidence.append(f"Technical score: {assessment.technical_score}/100.")
    else:
        evidence.append("Technical score: unavailable.")
    if assessment.technical_trend:
        evidence.append(f"Technical trend: {assessment.technical_trend}.")
    distance = distance_to_support_pct(assessment)
    if distance is not None:
        if distance < 0:
            evidence.append(f"Price is {_pct(abs(distance))} below modeled support.")
        else:
            evidence.append(f"Price is {_pct(distance)} above modeled support.")
    if assessment.pnl is not None:
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    return evidence


def _data_quality_evidence(assessment: PortfolioPositionAssessment) -> list[str]:
    flags = sorted(set(assessment.data_quality_flags))
    evidence = [f"Data-quality flag: {flag.replace('_', ' ')}." for flag in flags]
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
    elif assessment.freshness is Freshness.DELAYED:
        evidence.append("Price freshness: delayed.")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        evidence.append("Price freshness: historical only.")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        evidence.append("Price freshness: unavailable.")
    if assessment.pnl is None:
        evidence.append("PnL is unavailable.")
    if assessment.market_value is None:
        evidence.append("Market value is unavailable.")
    return evidence


def _append_freshness_evidence(
    assessment: PortfolioPositionAssessment,
    evidence: list[str],
    limitations: list[str],
) -> None:
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
        limitations.append("Price data is stale; ranking may have changed.")
    elif assessment.freshness is Freshness.DELAYED:
        evidence.append("Price freshness: delayed.")
        limitations.append("Price data is delayed; ranking may have changed.")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        evidence.append("Price freshness: historical only.")
        limitations.append("Price data is historical only.")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        evidence.append("Price freshness: unavailable.")
        limitations.append("Price data is unavailable.")


def _rank(items: list[PortfolioRankingItem], *, limit: int | None) -> tuple[PortfolioRankingItem, ...]:
    ranked = sorted(items, key=lambda item: (-item.score, item.symbol))
    if limit is not None:
        ranked = ranked[:limit]
    return tuple(ranked)


def _explain(
    symbol: str,
    label: str,
    score: float,
    method: str,
    evidence: list[str],
    limitations: list[str],
) -> str:
    main_evidence = evidence[0] if evidence else "No dominant evidence is available."
    parts = [
        f"{symbol} ranks for {label} because {main_evidence}",
        f"Score {score:.2f} used {method}.",
    ]
    if limitations:
        parts.append("Limitations: " + "; ".join(_dedupe(limitations)) + ".")
    parts.append("This is an evidence ranking, not an instruction to trade.")
    return " ".join(parts)


def _pnl_source_label(source: str) -> str:
    normalized = source.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"broker", "broker_reported", "provider_reported", "provider"}:
        return "Broker-reported PnL"
    if normalized in {"estimated", "estimate", "quote_derived"}:
        return "Estimated PnL"
    return "PnL"


def _money(value: float) -> str:
    return f"{value:+.2f}"


def _pct(value: float) -> str:
    return f"{value:.1f}%"


def _pct_suffix(value: float | None) -> str:
    return "" if value is None else f" ({value:+.1f}%)"


def _dedupe(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def _join_sentences(values: Iterable[str]) -> str:
    return "; ".join(value.rstrip(".") for value in values)

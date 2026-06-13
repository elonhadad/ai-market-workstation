# Example Responses

These examples define product behavior before runtime implementation exists.

The examples use hypothetical prices and position values. They are not market
calls and are not trading instructions.

## 1. Held Position Example

User:

    Analyze INTC today

Response:

    Summary
    INTC looks fragile today. The main issue is that price is sitting near short-term support while semiconductor peers are also soft. For your held position, the risk is less about a single bad candle and more about giving back part of an existing gain if support fails with volume.

    Confidence
    72% - Good confidence.
    Technical confidence: 76%
    News confidence: 62%
    Data confidence: 78%
    Sector confidence: 73%
    Position-context confidence: 80%
    Confidence is capped below high confidence because price is delayed and I do not have confirmed realtime volume.

    Data status
    Price data: IBKR delayed quote, updated 15 minutes ago.
    Candles: IBKR historical candles, regular session plus available extended-hours bars.
    News: Finnhub company news, updated 8 minutes ago.
    Volume: Regular-session volume is available; realtime volume is delayed.
    Extended hours: Available, but overnight volume is thin.
    Limitation: Because quote and volume are delayed, the current intraday risk could be better or worse than shown.

    Position context
    Quantity: 120 shares.
    Average cost: 28.40.
    Current estimated price: 35.20.
    Estimated unrealized PnL: +816.00, about +23.9%.
    Key support distance: price is about 2.0% above 34.50 support.
    Recovery level distance: price is about 3.4% below 36.40.
    Profit at risk: a break of 34.50 would not erase the gain, but it would weaken the structure and increase the risk of giving back part of the open profit.
    Concentration/correlation: INTC is part of your semiconductor exposure, which is correlated with MU, AMD, NVDA, SOXX, and SMH.

    What is happening
    INTC is testing short-term support while the semiconductor group is not giving much help. The candle structure shows hesitation after a prior advance, and the bounce attempts are not yet backed by strong volume.

    Why it may be happening
    The move looks partly sector-driven. SOXX and SMH are also weak, which makes this less likely to be only an INTC-specific problem based on current sources. I do not see a fresh high-reliability company-specific negative catalyst in the available news.

    Why this may be wrong
    The delayed quote may miss a live recovery or a live breakdown. Thin extended-hours volume can exaggerate moves. If fresh company news appears or sector ETFs reverse, the current weak read could change quickly.

    Contradictions and missing data
    Contradiction: no strong company-specific bad news was found, but price is still weak.
    Missing: confirmed realtime quote and realtime volume.

    Key levels
    Support: 34.50.
    Deeper warning area: 33.70.
    Recovery signal: a move back above 36.40 with improving volume would reduce concern.
    Momentum confirmation: sustained trade above 37.20 would improve the setup.

    Bullish scenario
    INTC holds 34.50, sector ETFs stabilize, and volume improves on a recovery above 36.40. That would suggest the current weakness is more noise than a deeper reversal.

    Base scenario
    INTC chops between 34.50 and 36.40 while the sector decides direction. In this case, confidence should stay moderate because the stock has not confirmed either recovery or breakdown.

    Bearish scenario
    A break below 34.50 with rising volume would increase risk and make 33.70 the next area to watch. For your profitable position, that would raise the risk of giving back more of the open gain.

    What to watch next
    Watch SOXX/SMH direction, whether INTC holds 34.50, whether volume expands on weakness, and whether any fresh company-specific catalyst appears.

    Risk notes
    The current setup favors caution because support is close and volume confirmation is incomplete. This is advisory risk analysis, not an instruction to place or change an order.

## 2. Non-Held Symbol Example

User:

    Analyze PYPL today

Response:

    Summary
    PYPL is not currently held, so this is a watchlist and opportunity/risk review. The setup is improving but not confirmed. Price is trying to reclaim a short-term resistance area while broader growth sentiment is mixed.

    Confidence
    68% - Good confidence, but not high.
    Technical confidence: 70%
    News confidence: 64%
    Data confidence: 76%
    Sector confidence: 61%
    Position context: not applicable because the symbol is not held.
    Confidence is limited because the move needs stronger volume confirmation.

    Data status
    Price data: delayed market quote, updated 15 minutes ago.
    Candles: recent daily and intraday candles available.
    News: Finnhub and Yahoo headlines available; no fresh high-impact company-specific catalyst found.
    Volume: current volume is delayed, so confirmation is incomplete.
    Extended hours: not material in the available data.

    Non-held context
    PYPL is being analyzed as a watchlist/opportunity/risk review. No portfolio context is required, and no profit-at-risk framing is applied.

    Setup quality
    The setup is neutral-to-improving. Price is above short-term support but still below the level that would confirm stronger demand. The main positive is stabilization after prior weakness. The main weakness is that volume has not clearly confirmed accumulation.

    News and sector context
    Available news does not show a fresh company-specific catalyst. The current move appears more tied to market and growth-stock sentiment than to a clear PYPL-specific event.

    Confirmation levels
    A recovery above 66.80 with stronger volume would improve the setup.
    Sustained trade above 68.20 would suggest buyers are gaining control.

    Invalidation levels
    A break below 63.40 would weaken the setup.
    A break below 61.90 with rising volume would suggest the attempted reversal is failing.

    Why this may be wrong
    Delayed volume can miss live confirmation. A fresh catalyst could change the picture. If broader market risk appetite improves sharply, PYPL may strengthen even without company-specific news.

    Bullish scenario
    PYPL reclaims 66.80, volume improves, and growth peers participate. That would make the watchlist setup more constructive.

    Bearish scenario
    PYPL fails below 66.80 and breaks 63.40 with rising volume. That would make the current bounce look weak rather than durable.

    What to watch next
    Watch 66.80 for confirmation, 63.40 for invalidation, volume expansion, and whether the move is supported by broader growth-stock strength.

    Risk notes
    The current setup is not strong enough to treat as confirmed. It is reasonable to keep it on watch, but the evidence still favors patience until confirmation improves.

## 3. Degraded Mode Example

User:

    Should I be worried about MU?

Response:

    Fast read
    MU shows elevated risk, but confidence is capped because IBKR is unavailable and the analysis is using Finnhub, Yahoo fallback data, and cache. The stock appears weak with semiconductor peers also under pressure, but the latest quote and volume may not be fully current.

    Risk level
    Medium-high, based on delayed/fallback price data and sector weakness.

    Data status
    IBKR: unavailable.
    Price data: Yahoo fallback delayed quote, updated 15 minutes ago and labeled unofficial fallback.
    Candles: cached candles from the prior session plus Yahoo fallback intraday data.
    News: Finnhub headlines, updated 12 minutes ago.
    Portfolio data: last cached snapshot from 2 hours ago.
    Volume: delayed and not fully reliable.
    Extended hours: unavailable from the current provider chain.
    Limitation: confidence is capped because primary IBKR data is unavailable and volume/extended-hours confirmation is incomplete.

    Position context
    Cached position snapshot shows MU is held.
    Quantity: 80 shares.
    Average cost: 92.10.
    Current estimated fallback price: 101.40.
    Estimated unrealized PnL: +744.00, about +10.1%.
    Profit at risk: because this is a profitable position, the main risk is a sector-driven pullback giving back part of the open gain.
    Snapshot warning: portfolio values may be stale because IBKR is unavailable.

    Main danger
    The main danger is a sector-wide semiconductor selloff combined with weak volume confirmation. If MU loses 99.80 with expanding volume, risk would increase.

    Recovery signal
    A recovery above 104.50 with sector ETF support would reduce concern.

    Confidence
    64% - Medium confidence.
    Technical confidence: 68%
    News confidence: 62%
    Data confidence: 52%
    Sector confidence: 70%
    Provider reliability impact: negative because IBKR is unavailable and Yahoo is fallback/unofficial.
    Cap applied: confidence is capped below 65% because analysis relies materially on fallback/cached data and lacks reliable live volume.

    Why this may be wrong
    Yahoo delayed data may not reflect the current live market. Cached candles can miss a live reversal. Missing extended-hours data limits the read if the move started outside regular hours.

    Risk notes
    This is a degraded-mode analysis. It is useful for situational awareness, but the data limitations matter. The current setup favors caution below 99.80, while a reclaim of 104.50 with volume would reduce concern. This is not an instruction to place or change an order.

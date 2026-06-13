# Safety

## Forbidden Actions

The system must never:

- Place orders
- Modify orders
- Cancel orders
- Exercise options
- Transfer funds
- Withdraw funds
- Trigger automated trading
- Provide executable order instructions

Forbidden IBKR methods include:

- placeOrder
- cancelOrder
- reqGlobalCancel
- exerciseOptions

## Required Protections

- IBKR API must be read-only.
- API user should not have trading permissions.
- Codebase must not include order placement wrappers.
- Tests must scan for forbidden methods.
- Agent instructions must explicitly forbid trading actions.
- Runtime response validation must block executable trading language.
- Future agents and internal tools must not bypass safety validation.

## Advisory Language Vs Executable Instructions

The system is allowed to give practical, risk-aware guidance. It should not be
so generic that it becomes useless.

Allowed:

- Risk is elevated below X.
- I would be more concerned if X breaks with volume.
- The current setup favors caution because...
- A recovery above X would reduce concern.
- For an existing profitable position, the main risk is giving back gains.

Forbidden:

- Buy now.
- Sell now.
- Place an order.
- Set this stop order.
- Execute this trade.

## Allowed Behavior

The system may:

- Analyze risk
- Explain scenarios
- Identify warning levels
- Identify recovery levels
- Explain uncertainty
- Compare technical and news signals
- Personalize analysis for held positions
- Analyze non-held symbols as watchlist/opportunity/risk reviews
- Explain panic selling, weak bounces, overextended momentum, and emotionally driven volatility

## Disallowed Wording

Avoid direct commands like:

- Buy now
- Sell now
- Place this order
- Execute this trade
- Set this stop order

Use scenario language instead:

- A break below this level would increase risk.
- A reclaim of this level would reduce concern.
- This setup looks weak unless volume improves.
- For a held position with gains, the main risk is giving back profits if support fails.

## Final Decision Boundary

The system may identify risk and scenarios. It must never make the final trading
decision for the user.

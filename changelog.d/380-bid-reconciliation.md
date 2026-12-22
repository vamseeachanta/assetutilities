### Bid-tab reconciliation
- Add `calculations.bid_reconciliation`: checks vendor quotes against a bill of quantities for extension errors, missing and extra items, and unit-rate outliers by modified z-score (Iglewicz and Hoaglin, 1993). Comparisons and totals use exact decimal arithmetic, so values exactly at a limit pass and nothing overflows silently. First slice of #380.

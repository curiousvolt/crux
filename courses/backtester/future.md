The fifteen stages build a clean data loader, performance metrics, an honest event loop, a mark-to-market portfolio ledger, trading costs, limit/stop order execution with a per-bar volume cap, a full backtest cross-checked against `backtrader`, causal rolling features, next-open forward return labels, purged gapped rolling walk-forward splits, ridge regression cross-checked against `scikit-learn`, your own walk-forward plan, a non-linear decision tree with a gate between signal and luck, position sizing with your own trading rule, the Deflated Sharpe Ratio, and an end-to-end walk-forward pipeline tested on real BTCUSDT daily bars. These next steps show what the current tests cannot check and where the backtester can grow next.

## Margin, buying power, and short-borrow costs

Right now `portfolio` and `costs` allow unlimited negative cash and negative share positions with no financing charges. Add initial and maintenance margin rules, order rejection for insufficient buying power, cash interest, and daily borrow fees on short positions.

## Queue position, market impact, and bar-path ambiguity

OHLC bars hide the order of events inside a day: if a bar touches both a limit price and a stop price, or fills only part of a limit order, historical daily data cannot tell you where your order sat in the queue. Add square-root market-impact models, probabilistic fill models for touching limits, and intraday tick or minute replay.

## Corporate actions and adjusted prices

Unadjusted historical bars break across stock splits and dividends: a 2-for-1 split looks like a 50 percent crash to `metrics` and triggers a fake drawdown. Add split-factor and dividend adjustment logic while keeping unadjusted prices for share-count accounting.

## Strategy API, nested tuning, and combinatorial purging

Stages 8 to 10 produce causal features, realistic labels, and purged rolling walk-forward folds as standalone CLI outputs. Connect them to a live strategy interface that receives only bars up to day `t` (enforced by slicing or a cursor object so code physically cannot peek at `t + 1`), run hyperparameter tuning strictly inside each training fold, and add post-test embargoing for combinatorial purged cross-validation.

## Point-in-time datasets and cross-asset alignment

The truncation check in stage 8 catches look-ahead bugs inside a single clean price file, and stage 10 purges overlapping labels on a single bar index. The tests cannot catch restated corporate fundamentals (where a vendor overwrites an old earnings report after the fact), cross-asset alignment bugs across exchanges with different holidays and close times, or feature scaling leaked outside your `splits` loop. Load point-in-time vintages and assert fit-on-train-only preprocessing pipelines.

## Survivorship bias and real market feeds

Stage 7 cross-checks single-asset fills, commissions, and ending equity against `backtrader` on synthetic bars without a volume cap or margin rejection. The tests still cannot detect survivorship bias (testing only on stocks that still exist today), delistings, ticker symbol reuse, timezone bugs across international exchanges, or multi-asset portfolio synchronization. Load a real historical universe with delisted symbols and extend the cross-check to cover slippage, volume fillers, and margin rules.

## Feature calibration, probabilities, and portfolio sizing

Stages 11 to 14 test each modeling step in isolation on synthetic data: `ridge` on well-conditioned datasets, `predict` on IID non-linear band (`abs(f1) < 0.5`) and coin-flip labels, `plan` and `gate` on invented markets whose rules the test knows, `size` on a single asset with invented opinions, and `dsr` assuming independent trials. Real financial returns are autocorrelated, non-stationary, and cross-sectionally correlated across assets. Extend the pipeline with probability calibration (Platt scaling or isotonic regression), volatility targeting and covariance-aware portfolio optimization, purging between the five blocks of `predict` when its labels overlap, and effective-trial clustering (such as clustering correlated backtests) before computing the Deflated Sharpe Ratio.

## Live deployment, multi-asset holdouts, and execution realism

Stage 15 connects the pieces into an honest single-asset run on daily BTCUSDT spot bars using unscaled features, a fixed 0/1 long-or-flat rule, flat basis-point costs, and a single frozen model on the holdout year. It does not simulate order-book depth, maker/taker fee tiers, funding rates, exchange outages, or partial fills across multiple correlated assets. Extend the pipeline with train-only feature standardization, periodic out-of-sample monitoring and drift checks, multi-asset risk budgeting, and real-time exchange fee schedules (while keeping holdout data strictly isolated from tuning and adhering to each market data provider's license terms).

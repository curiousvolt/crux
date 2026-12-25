The seven stages build a clean data loader, performance metrics, an honest event loop, a mark-to-market portfolio ledger, trading costs, limit/stop order execution with a per-bar volume cap, and a full backtest cross-checked against `backtrader`. These next steps show what the current tests cannot check and where the backtester can grow next.

## Margin, buying power, and short-borrow costs

Right now `portfolio` and `costs` allow unlimited negative cash and negative share positions with no financing charges. Add initial and maintenance margin rules, order rejection for insufficient buying power, cash interest, and daily borrow fees on short positions.

## Queue position, market impact, and bar-path ambiguity

OHLC bars hide the order of events inside a day: if a bar touches both a limit price and a stop price, or fills only part of a limit order, historical daily data cannot tell you where your order sat in the queue. Add square-root market-impact models, probabilistic fill models for touching limits, and intraday tick or minute replay.

## Corporate actions and adjusted prices

Unadjusted historical bars break across stock splits and dividends: a 2-for-1 split looks like a 50 percent crash to `metrics` and triggers a fake drawdown. Add split-factor and dividend adjustment logic while keeping unadjusted prices for share-count accounting.

## Strategy API and walk-forward testing

Build a strategy interface that receives only bars up to day `t` (enforced by slicing or a cursor object so code physically cannot peek at `t + 1`). Evaluate parameter choices on out-of-sample walk-forward windows to expose overfitting.

## Survivorship bias and real market feeds

Stage 7 cross-checks single-asset fills, commissions, and ending equity against `backtrader` on synthetic bars without a volume cap or margin rejection. The tests still cannot detect survivorship bias (testing only on stocks that still exist today), delistings, ticker symbol reuse, timezone bugs across international exchanges, or multi-asset portfolio synchronization. Load a real historical universe with delisted symbols and extend the cross-check to cover slippage, volume fillers, and margin rules.

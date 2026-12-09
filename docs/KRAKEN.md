# Kraken spot depth

Read one top-N snapshot for personal local research, validate the market and levels, then display quoted prices and sizes. Use a free public endpoint with no account or trading credentials. The default research engine stays offline.

Run `uv run --locked python -m order_book_visualizer.kraken --personal-research --pair BTC/USD --count 10`. ETH/USD is also supported. Each bar represents one level relative to the largest displayed size, with a minimum of one character. Spread is the best ask minus the best bid in quote currency.

To save evidence, add `--save ~/.kraken-depth-001.json`. Choose a fresh private path outside Git. The command refuses overwrites. The receipt includes raw UTF-8 with per-level Unix update times, its SHA-256, local UTC receipt time and normalized levels. Recompute SHA-256 over the UTF-8 bytes of raw_utf8 before reuse. The hash detects accidental changes only. Delete private receipts when no longer needed.

The [Depth endpoint](https://docs.kraken.com/api-reference/market-data/get-order-book) supplies aggregated displayed quantities. Sequence and aggregate publication time remain null. A snapshot cannot prove continuity or classify cancellations. Keep it separate from sequenced delta replay. No freshness guarantee applies. Check [applicable terms](https://www.kraken.com/legal) before use and keep data private.

The client makes one HTTPS request with an eight-second socket timeout and a 512,000-byte limit. Do not poll in a loop. Respect [rate limits](https://support.kraken.com/articles/206548367-what-are-the-api-rate-limits-). On failure, check connectivity, clock, limits and output path before retrying. An interrupted write may leave a partial file. Discard it. No stale fallback is displayed.

Run `uv run --locked pytest tests/test_kraken.py` for synthetic malformed, crossed, duplicate, future, HTTP and file failure checks. Streaming recovery and checksum verification remain separate work.

## Replay without a network

Run `uv run --locked python -m order_book_visualizer.kraken --personal-research --replay ~/.kraken-depth-001.json` to inspect a saved observation. The command rebuilds levels and spread from the raw response and compares the entire receipt, including its SHA-256. An incomplete, future or inconsistent receipt fails. Replay opens no network connection and labels the display as a saved observation. The receipt is unsigned, so the consistency check cannot authenticate the provider or original receipt time. Keep the file private.

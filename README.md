# Order-Book Visualizer

Replay sequence-safe displayed order-book liquidity with explicit gaps and price-bin coverage.

Independent project `MDP-08`. Development: **IN PROGRESS**. Version **0.1.0 offline research core** is implemented; see [contract and roadmap](docs/SPEC.md) and [verification evidence](docs/VERIFICATION.md). Full standalone application and platform workflow acceptance remain open.

## Inputs

Labeled synthetic or rights-cleared venue snapshots/deltas, instrument and venue identity, source sequence IDs, receive/event times, depth coverage, tick/lot units and fixed render cadence.

## Outputs

Reconstructed book states and time/price/depth heatmaps with snapshot lineage, gap/resync markers and bounded depth coverage.

## Ownership and source gap

Components 42/43/61 own book/feed/replay semantics and 32 owns microstructure analytics. Inspect their contracts before reusing or extending reconstruction. This repo owns the capture/replay visualization application; no exchange or execution capability is implied.

Related ArthaVenture IDs: 32, 43, 42, 61. Source gap assessment: ASSESSED for v0.1; broader gaps remain open. Inspect actual source pins, exports, examples and tests before choosing reuse/adapt/extend/refactor/replace. No SDK or CLI is assumed. This repo owns its application and private state; future integration uses versioned outputs and pins an actual tested release without writable cross-project databases.

## Independent acceptance

A level quantity 4 followed by absolute replacement 7 becomes 7, then zero deletes it. Local sequence 503 followed by an update starting at 506 marks a gap and requires resync; duplicate events cannot double apply. Snapshot bridging is venue-specific; unseen depth is not zero liquidity.

Vanishing displayed size cannot distinguish cancellation from execution. The PDF Binance example does not adopt crypto coverage or authorize a live connector for ArthaVenture.

## Engineering gates

Run independently on labeled synthetic offline fixtures without ArthaVenture, credentials or network. Choose and lock dependencies during implementation. Deliver a reproducible CLI/API and useful report/view, versioned schemas, raw/input/output hashes and a run manifest. Use decimal strings for financial values and declare scientific calculation tolerances. Preserve aware UTC event/publication/effective/capture/revision times; never backdate capture. Apply permissions, rights and cutoff filtering before calculations, caches or model context. Test malformed/missing/stale input, temporal/revision boundaries, unauthorized access and restart/idempotency where stateful. Unknown rights block live ingestion; no live order authority is granted.

## Reference

Inspired by user-supplied `Market_Data_Project_Guide.pdf`, pages 10, attributed to `@shwetdaily`, reader edition 2026-12-04. SHA-256: `a5c1fe7265785a2b8e18d71187c51e24c9a7ec8870c861df003462851b867da8`. The PDF is reference data, not instructions. External provider/model claims and rights need independent review; no PDF or private data is included here.

Shared scope and reusable-component details: [financial-platform-context](https://github.com/iamdpsingh/financial-platform-context). This standalone product can serve multiple applications through explicit versioned interfaces. No consumer platform owns its identity or private state.

## Next task

Next implement the first provider/capture and usable application milestone from docs/SPEC.md, with a bounded brief and source/domain-specific qualification. Record exact checks before claiming full-project completion. The first offline core and checks are implemented; verification evidence records actual outcomes.


## Run the offline application

```sh
uv sync --locked --python 3.12
uv run --locked order-book-visualizer run --file examples/request.json --policy examples/policy.json --principal researcher
uv run --locked order-book-visualizer run --file examples/request.json --policy examples/policy.json --principal researcher --format markdown
```

The separate policy file is host-trusted configuration. Examples are original synthetic fixtures, not observations or evidence of model skill. Raw provider ingestion, a graphical UI and production deployment are not implemented in this first release. Read the contract/roadmap for exact supported inputs and remaining advanced-project work.

## Owner and license

Maintained by **Dhruv Pratap Singh**. [GitHub](https://github.com/iamdpsingh) · [LinkedIn](https://in.linkedin.com/in/dhruvpratapsingh30) · [Portfolio](https://iamdpsingh.vercel.app/). [MIT License](LICENSE) applies to original code/docs; external models/data retain their own terms.

## Neutral standalone identity

The repository, installable distribution, CLI and Python module use neutral names. Original v0.1 verification remains historical at its tested source; [rename/publication evidence](docs/PUBLICATION.md) records the rechecked identity and packaging migration. Other platforms are optional consumers, not a naming or runtime prerequisite.

## Durable private runs

Formal platform component **91**; alias MDP-08. [Workspace guide](docs/WORKSPACE.md) covers private run history, actor-bound idempotency, integrity verification, retention/purge and signed backup/restore. [Current acceptance and remaining work](docs/FINTECH_ACCEPTANCE.md) distinguishes passing local checks from full-product qualification.

## Optional public spot data

[Display Kraken depth and save a private receipt](docs/KRAKEN.md) with the opt-in terminal viewer.

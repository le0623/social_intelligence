# Social Intelligence Spec

## Purpose

This repository is the platform data layer for social intelligence work.

It should become the single place that:

1. Collects platform data from Telegram, Discord, and Twitter/X
2. Exposes hooks and listeners for new messages
3. Stores archive data in a stable, queryable form
4. Exposes CLI and tool interfaces so other layers can consume this repo without calling platform APIs directly
5. Maintains a persona registry for cross-platform identity linking
6. Feeds a separate reporting layer that generates daily summaries, alerts, and analysis

This repo is not the reporting layer itself. It is the data and integration layer that reporting jobs should build on top of.

## Main Requirement

The target architecture is:

1. Layer 1: platform data
2. Layer 2: reports and intelligence

Layer 1 must do both:

- write-side ingestion
- read-side query access over stored data

Layer 2 must only consume:

- normalized data
- archive/query interfaces
- daily aggregate/query interfaces
- persona registry data

Layer 2 must not talk directly to Telegram, Discord, or Twitter/X APIs.

## What This Repo Must Provide

### Platform ingestion

For each platform:

- backfill history
- incremental sync
- real-time listener, stream, or webhook handling
- normalized event/message output
- checkpointing and resume support

### Stored data access

For already-ingested data:

- last day messages
- messages by source
- messages by platform
- messages by keyword/date range
- archive target listing
- daily summary inputs

### Persona registry

For identities tracked across platforms:

- one JSON file per persona
- multiple platform accounts per persona
- optional aliases, labels, and metadata
- stable persona IDs used by reports and downstream tools
- persona linking as an overlay on top of raw platform identity

### Stable interface

This repo must expose a stable interface for downstream use via:

- CLI commands
- Python package modules
- later, optional service endpoints if needed

The CLI is part of the product contract, not just an operator convenience.

## Core Identity Design

The repository should not evolve toward one file per platform entity.

That approach duplicates identities, breaks cross-platform reasoning, and makes reporting messy.

The correct model is:

- one persona record
- many linked platform accounts

Examples:

- one person with a Telegram username, Discord username, and Twitter handle
- one company with an official Discord presence, Telegram channel, and Twitter account
- one bot or news source with multiple platform identities

### Persona storage model

Store persona definitions in:

- `personas/*.persona.json`

Each persona file should contain:

- `persona_id`
- `canonical_name`
- `aliases`
- `labels`
- `accounts`
- `metadata`

Each account block should contain platform-specific identity information such as:

- platform
- username
- display name
- user ID if known
- server name for Discord where relevant
- channel names where relevant
- tags
- metadata

### Persona design rules

- raw platform IDs remain authoritative for ingestion
- persona linking is additive, not destructive
- one message may link to zero or one persona by default
- ambiguous linking should remain unresolved instead of guessed
- reports should prefer persona IDs over raw usernames when available

### Persona linking outputs

Normalized records should eventually support:

- `persona_id`
- `persona_confidence`
- `persona_match_method`

Example `persona_match_method` values:

- exact_username
- exact_user_id
- configured_source_mapping
- alias_match

## Current Repository Shape

Current implementation lives here:

```text
social_intelligence/
  cli.py
  main.py
  listener.py
  SPEC.md
  personas/
    README.md
    example.persona.json
    persona.schema.json
  src/social_intelligence/
    common/
      paths.py
      settings.py
    connectors/
      telegram/
        config.py
        scraper.py
        main.py
        listener.py
      discord/
        scraper.py
      twitter/
        __init__.py
    data/
      archive.py
    personas/
      models.py
    reports/
      __init__.py
      README.md
    cli.py
  data/
  .data/
```

Meaning of the main areas:

- `src/social_intelligence/connectors/telegram/`
  Telegram scraping and listener logic
- `src/social_intelligence/connectors/discord/`
  Discord archive collection logic
- `src/social_intelligence/connectors/twitter/`
  reserved placeholder for the Twitter/X connector
- `src/social_intelligence/data/`
  storage implementations, currently Discord archive storage
- `src/social_intelligence/common/`
  shared path and settings resolution
- `src/social_intelligence/personas/`
  persona registry models and loading helpers
- `src/social_intelligence/cli.py`
  unified CLI entrypoint for the repo
- `data/`
  checked-in sample data and report artifacts only
- `personas/`
  one JSON file per persona plus schema/template docs
- `.data/`
  runtime-only local state, databases, exports, browser profiles, and resume files

## Current CLI Contract

Current entrypoints:

- `python cli.py ...`
- `PYTHONPATH=src python -m social_intelligence.cli ...`
- legacy compatibility:
  - `python main.py ...`
  - `python listener.py ...`

### Current implemented commands

Telegram:

- `python cli.py telegram scrape ...`
- `python cli.py telegram listen ...`

Discord:

- `python cli.py discord archive-channel ...`
- `python cli.py discord archive-subnets ...`
- `python cli.py discord targets`
- `python cli.py discord messages --target-id N`
- `python cli.py discord subnet-summary ...`

### CLI behavior requirements

The CLI must be usable by:

- humans
- cron jobs
- PM2/systemd jobs
- a separate reporting layer
- future tool wrappers

That means:

- machine-readable output should default to JSON where practical
- exit codes must be meaningful
- commands should be deterministic and scriptable
- commands should not require interactive prompts except where login/bootstrap is unavoidable

## Required Future CLI Contract

The repo should converge toward one stable CLI namespace, for example:

- `si ingest telegram backfill --source @channel --since 2026-03-01`
- `si ingest telegram listen --source @channel`
- `si ingest discord backfill --source guild/channel`
- `si ingest discord listen --source guild/channel`
- `si ingest twitter backfill --source username --since 2026-03-01`
- `si ingest twitter webhook-server`
- `si query messages --last 1d`
- `si query messages --platform telegram --source @channel --since 2026-03-20T00:00:00Z`
- `si query messages --platform discord --source guild/channel --contains "bittensor"`
- `si query messages --platform twitter --source username --limit 100`
- `si query messages --persona autoppia --last 1d`
- `si query targets --platform discord`
- `si query summary --date 2026-03-20`
- `si personas list`
- `si personas show --persona autoppia`
- `si personas validate --file personas/autoppia.persona.json`
- `si report daily --date 2026-03-20`

The current `python cli.py ...` layout is acceptable during transition, but the command surface should evolve toward this contract.

## Hook and Listener Integration Contract

This repo must make it easy to connect platform events to storage and downstream processing.

For each platform connector, define three stages:

1. Collector
   - receives data from backfill, listener, stream, or webhook

2. Normalizer
   - converts platform-native payloads to the canonical schema

3. Sink
   - persists raw payloads
   - persists normalized records
   - emits checkpoints

The contract should look like this:

- `backfill(source, since, until, limit)`
- `listen(source, handler)`
- `handle_webhook(payload)` where relevant
- `normalize(raw_event)`
- `store_raw(raw_event)`
- `store_normalized(record)`
- `save_checkpoint(source, state)`
- `load_checkpoint(source)`

### Hook wiring rule

Hooks must plug into storage through a stable handler boundary.

Meaning:

- platform-specific listeners must not write ad hoc files directly unless that is the current transitional implementation
- long term, listeners should call a shared sink or ingestion service
- downstream jobs should not care whether a message came from backfill, polling, or real-time hooks

### Downstream usage rule

Anything outside this repo should consume:

- CLI query commands
- normalized tables
- archive exports
- persona registry definitions

and should not consume:

- Telethon objects
- Discord page DOM structures
- raw webhook payload shapes

## Canonical Message Schema

Every platform must normalize into one shared structure:

```json
{
  "platform": "telegram|discord|twitter",
  "source_id": "native channel/server/user id",
  "source_type": "channel|server|user|stream",
  "source_name": "human readable source",
  "message_id": "native message id",
  "thread_id": "optional",
  "author_id": "native author id",
  "author_username": "optional",
  "author_display_name": "optional",
  "persona_id": null,
  "persona_confidence": null,
  "persona_match_method": null,
  "text": "normalized text",
  "created_at": "ISO-8601 timestamp",
  "edited_at": null,
  "reply_to_message_id": null,
  "has_media": false,
  "links": [],
  "metrics": {},
  "raw_event_id": "pointer to raw event"
}
```

Dedup key:

- `platform + source_id + message_id`

## Storage Contract

Storage must preserve both:

- raw platform payloads for replay/debugging
- normalized records for querying and reports

Recommended target state:

- Postgres as the main normalized/query store
- optional local files/SQLite during transition

Minimum logical tables:

- `sources`
- `ingest_runs`
- `raw_events`
- `messages`
- `message_links`
- `personas`
- `persona_accounts`
- `daily_message_facts`
- `daily_reports`

### Current transitional storage

Today the repo uses:

- Telegram: JSON archives
- Discord: SQLite archive store in `src/social_intelligence/data/archive.py`
- Personas: JSON files in `personas/`

This is acceptable for now, but new work should move toward a shared normalized storage model.

## Query Contract

The data layer must support these query patterns efficiently:

- last 24h messages across all platforms
- messages for one source over a date range
- messages containing a keyword or phrase
- list of archive targets for a platform
- messages for a persona
- persona-to-account lookup
- daily counts by platform and source
- top links and domains for a date
- top authors for a date

Required data-layer query functions:

- `get_messages(filters)`
- `get_message_by_id(platform, source_id, message_id)`
- `get_daily_messages(source, date)`
- `get_daily_summary(source, date)`
- `get_sources()`
- `get_persona(persona_id)`
- `get_messages_for_persona(persona_id, filters)`
- `resolve_persona(platform, account_fields)`

## Layer Boundary for Reports

The reporting layer must be able to do things like:

- fetch last day of messages
- fetch messages for a source on a date
- fetch messages for a persona
- fetch top links/domains for a date
- fetch prior baseline for anomaly comparison

Example boundary:

- Layer 1:
  `si query messages --persona autoppia --last 1d`
- Layer 2:
  `si report daily --date 2026-03-20`

Reports may call the CLI or Python interfaces from this repo, but they must not reach out to platform APIs directly.

## Platform Notes

### Telegram

Current:

- Telethon history scraping
- incremental update mode
- real-time listener
- JSON archive outputs

Required evolution:

- move toward normalized storage
- add stable query interface over stored Telegram data
- keep legacy entrypoints working during transition

### Discord

Current:

- Playwright-based archive collection
- SQLite archive target/message store
- subnet archive workflows
- archive target and message query commands

Required evolution:

- add normalized message output
- add real-time Discord listener path
- keep archive and query tooling under the unified CLI

### Twitter/X

Current:

- placeholder package path only

Required evolution:

- add backfill connector
- add webhook or stream listener
- put provider-specific logic behind a connector boundary
- default-secure webhook verification

## Security Requirements

- no committed secrets
- use env or secret manager only
- ignore all auth/session/browser runtime files in git
- preserve auditability for ingest runs
- validate webhook signatures or API keys by default
- keep runtime data in `.data/`, not in tracked source paths

## Implementation Priorities

1. Keep this repo as the single `main` branch source of truth
2. Keep CLI interfaces stable while restructuring internals
3. Add Twitter/X under `src/social_intelligence/connectors/twitter/`
4. Add normalized shared storage
5. Add query commands over existing stored data
6. Add persona-aware linking and queries
7. Add reporting layer modules on top of the data layer

## Definition of Done for This Repo

This repo is in the right shape when:

- Telegram, Discord, and Twitter/X all live under `src/social_intelligence/connectors/`
- backfill and hook/listener paths exist for each platform
- persona definitions live in `personas/` and are used as the cross-platform identity layer
- stored data is queryable through stable CLI commands
- downstream reporting jobs can consume this repo without direct platform API access
- the CLI and package layout clearly show developers where to add new connectors, personas, storage, and reports

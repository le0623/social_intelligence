# Social Intelligence Unified Design

## Goal

Build one repo on `main` with two clean layers:

1. Platform data layer
   - Collect Telegram, Discord, and Twitter/X messages
   - Support both historical backfill and real-time ingestion
   - Normalize all messages into one shared schema
   - Expose a CLI for ingestion and maintenance jobs
   - Expose a CLI and internal tools to query existing stored data

2. Reporting layer
   - Read normalized daily data only
   - Generate daily reports, summaries, exports, and alerts
   - Never call platform APIs directly

## Scope

This is not a general-purpose agent platform.

This system should do four things well:

1. Ingest messages from multiple social platforms
2. Normalize and persist them safely
3. Serve stored data through a stable query interface
4. Produce repeatable daily intelligence reports

## Non-Goals

- No direct LLM calls inside scrapers
- No platform-specific parsing inside reports
- No mixing ad hoc scripts across branches
- No secrets in repo

## Repository Layout

```text
social_intelligence/
  src/
    connectors/
      telegram/
      discord/
      twitter/
    pipeline/
      schemas/
      storage/
      ingest/
      jobs/
      cli/
    reports/
      daily/
      weekly/
      templates/
      alerting/
  data/
    raw/
    normalized/
    reports/
  tests/
  docs/
```

## Architecture

### Layer 1: Platform Data

This layer is both:

- write-side infrastructure for collection
- read-side infrastructure for querying stored data

Responsibilities:

- Call platform APIs
- Backfill history
- Receive real-time events
- Save raw payloads
- Normalize into a canonical message schema
- Upsert normalized messages
- Maintain checkpoints
- Expose query access to normalized messages
- Expose query access to daily aggregates

Each connector must implement the same contract:

- `backfill(source, since, until, limit)`
- `listen(source, handler)`
- `normalize(raw_event)`
- `load_checkpoint(source)`
- `save_checkpoint(source, state)`

The platform data layer must also expose query functions over stored data:

- `get_messages(filters)`
- `get_message_by_id(platform, source_id, message_id)`
- `get_daily_messages(source, date)`
- `get_daily_summary(source, date)`
- `get_sources()`

### Layer 2: Reports

Responsibilities:

- Read normalized data
- Read daily aggregates
- Generate deterministic outputs for a given date
- Produce JSON and Markdown artifacts

Reports must not call Telegram, Discord, or Twitter APIs.

## Canonical Message Schema

Every platform must normalize into one structure:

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

## Storage

Use Postgres as the primary store.

Minimum tables:

- `sources`
- `ingest_runs`
- `raw_events`
- `messages`
- `message_links`
- `daily_message_facts`
- `daily_reports`

Raw payloads must be preserved for replay and debugging.

Normalized records must be queryable without parsing raw JSON.

Minimum query patterns the schema must support efficiently:

- last 24h messages across all platforms
- messages for one source over a date range
- messages containing a keyword or phrase
- daily counts by platform and source
- top links and domains for a date
- top authors for a date

## CLI

Provide one CLI entrypoint, for example `si`.

Required commands:

- `si ingest telegram backfill --source @channel --since 2026-03-01`
- `si ingest telegram listen --source @channel`
- `si ingest discord backfill --source guild/channel`
- `si ingest discord listen --source guild/channel`
- `si ingest twitter backfill --source username --since 2026-03-01`
- `si ingest twitter webhook-server`
- `si normalize run --date 2026-03-20`
- `si report daily --date 2026-03-20`

Required query commands:

- `si query messages --last 1d`
- `si query messages --platform telegram --source @channel --since 2026-03-20T00:00:00Z`
- `si query messages --platform discord --source guild/channel --contains "bittensor"`
- `si query messages --platform twitter --source username --limit 100`
- `si query summary --date 2026-03-20`
- `si query sources`

The CLI is not just an operator tool. It is the stable interface that a second layer, scheduled jobs, and downstream tools should call.

## Platform Notes

### Telegram

- Reuse current Telethon scraping and listener logic
- Move it into `src/connectors/telegram/`
- Support full backfill and incremental updates

### Twitter/X

- Reuse the current `tweets` branch only as connector logic
- Put provider-specific logic behind a connector interface
- Do not expose provider assumptions to the report layer
- Webhook authentication must be enabled by default

### Discord

- Implement both history retrieval and live ingestion
- Normalize messages into the same message schema

## Daily Processing

Scheduled daily jobs should compute:

- message counts by platform and source
- active authors
- top links and domains
- keyword/entity frequencies
- reply activity
- spike or anomaly signals against recent baseline

These facts should feed the report layer.

These facts should also be queryable directly without regenerating a report.

## Daily Report Output

Required sections:

1. Top conversations
2. Top links and domains
3. Notable mentions and entities
4. Cross-platform topics
5. Unusual spikes or anomalies
6. Important new messages from the day

Output formats:

- JSON
- Markdown

Optional later:

- HTML
- email/slack/telegram delivery

## Tooling Contract Between Layers

Layer 2 must not call platform APIs directly.

Layer 2 may only access:

- normalized message tables
- daily aggregate tables
- stable query commands or interfaces exposed by layer 1

This means report jobs should be able to do things like:

- fetch last day of messages
- fetch all messages for a source on a date
- fetch top links and domains for a date
- fetch prior baseline for anomaly comparison

Example boundary:

- Layer 1 command: `si query messages --source @foo --last 1d`
- Layer 2 command: `si report daily --date 2026-03-20`

Layer 2 can call layer 1 query tooling, but it must not know whether data originally came from Telegram, Discord, or Twitter-specific APIs.

## Operations

Run two job classes:

Long-running:

- Telegram listener
- Discord listener
- Twitter webhook receiver

Scheduled:

- backfill catch-up jobs
- normalization jobs
- daily aggregation jobs
- daily report generation
- health checks

## Security Requirements

- Remove committed secrets from repo history-facing files
- Use env or secret manager only
- Ignore all session/auth files in git
- Preserve audit logs for ingest runs
- Validate webhook signatures or API keys by default
- Separate raw data retention policy from report retention policy

## Delivery Plan

### Phase 1: Foundation

- Merge branch intent into `main`
- Pick one runtime stack
- Create folder structure
- Add canonical schema
- Add Postgres schema and migrations
- Add shared CLI skeleton

### Phase 2: Connector Refactor

- Refactor Telegram into connector form
- Refactor Twitter into connector form
- Add raw and normalized persistence
- Add checkpointing

### Phase 3: Discord

- Implement Discord backfill
- Implement Discord live ingestion
- Normalize to shared schema

### Phase 4: Reporting

- Build daily aggregation jobs
- Build report generator
- Emit JSON and Markdown daily outputs

### Phase 5: Intelligence Features

- keyword extraction
- entity extraction
- topic grouping
- anomaly detection
- alerting

## Recommendation

Do not send the earlier long-form brainstorm directly to devs.

Send this spec instead, then break it into tickets:

- storage and schema
- unified CLI
- Telegram connector
- Twitter connector
- Discord connector
- query tooling over stored data
- daily aggregation
- daily report generation
- security hardening

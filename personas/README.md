# Personas

Persona definitions are the cross-platform identity layer for this repository.

Use one JSON file per persona, not one file per platform entity.

Each persona should describe:

- canonical identity
- aliases
- platform accounts
- tags and labels
- free-form metadata

Example:

- `personas/autoppia.json`
- `personas/bittensor_guru.json`

Why this exists:

- one person, team, org, or bot can appear on multiple platforms
- reports should reason about personas, not only raw platform usernames
- hooks, listeners, and query tools should be able to link messages back to a persona record

Current design rule:

- platform-specific raw IDs remain in ingested records
- persona linking is an overlay, not a replacement for raw platform identity

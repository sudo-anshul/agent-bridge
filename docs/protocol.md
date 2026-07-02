# agent-bridge protocol

This document defines the v1 on-disk protocol used by `agent-bridge`.

The protocol is intentionally simple:

- one project-local directory named `.agent-bridge/`
- one JSON file per runtime record
- one Markdown prompt file per configured agent
- cooperative ownership rather than distributed consensus

## Goals

- provide a shared mailbox and claim model for multiple agents in one repo
- keep records inspectable without importing Python code
- make third-party clients possible through a stable on-disk format

## Non-goals

- push notifications
- security boundaries between agents
- semantic lock detection for arbitrary path patterns
- distributed consistency across unreliable filesystems

## Bridge root

Every initialized project contains:

```text
.agent-bridge/
  config.json
  README.md
  .gitignore
  messages/
  status/
  claims/
  prompts/
```

## Config

`config.json` is the registry for named agents and protocol metadata.

Example:

```json
{
  "protocol_version": 1,
  "created_at": "2026-07-02T08:00:00Z",
  "agents": {
    "codex": {
      "name": "codex",
      "prompt_file": ".agent-bridge/prompts/codex.md",
      "metadata": {
        "kind": "coding-agent"
      }
    }
  }
}
```

Rules:

- `agents` is a map keyed by normalized agent name
- `prompt_file` is relative to the project root
- `metadata` is free-form JSON

Commands accept arbitrary agent names, even if they are not present in config. Config exists to document the expected participants and generate prompts.

Recommended naming convention:

- lowercase slugs such as `claude`, `codex`, `gemini-cli`, `cline`

## Message records

Stored in `.agent-bridge/messages/<id>.json`

Schema:

```json
{
  "id": "20260702T081409Z-claude-to-codex-proposed-plan-a1b2c3",
  "kind": "message",
  "from": "claude",
  "to": "codex",
  "subject": "Proposed plan",
  "body": "Concrete request or reply",
  "created_at": "2026-07-02T08:14:09Z",
  "status": "unread",
  "acknowledged_by": null,
  "acknowledged_at": null
}
```

Rules:

- `status` is `unread` or `read`
- `acknowledged_*` fields are `null` until read
- ids are unique and ordered by UTC timestamp prefix
- readers should tolerate unknown fields

## Status records

Stored in `.agent-bridge/status/<agent>.json`

Schema:

```json
{
  "kind": "status",
  "agent": "codex",
  "updated_at": "2026-07-02T08:20:00Z",
  "text": "Reviewing auth flow and waiting on Claude docs feedback."
}
```

There is one mutable status record per agent.

## Claim records

Stored in `.agent-bridge/claims/<id>.json`

Schema:

```json
{
  "id": "20260702T081632Z-codex-package-impl-d4e5f6",
  "kind": "claim",
  "agent": "codex",
  "scope": "src/auth/*",
  "note": "Updating login flow",
  "created_at": "2026-07-02T08:16:32Z",
  "status": "active",
  "released_at": null
}
```

Rules:

- `status` is `active` or `released`
- claims are append-only
- release changes `status` and sets `released_at`
- v1 overlap protection only checks exact scope string matches
- one active claim per scope is a convention and guardrail, not a security boundary

## Prompt files

Stored in `.agent-bridge/prompts/<agent>.md`

These are guidance files for humans and agent frontends. They are optional and are not required for protocol interoperability.

## Git behavior

`agent-bridge init` writes a `.agent-bridge/.gitignore` that ignores runtime message, claim, and status records while allowing config and prompt files to be committed if the host repo chooses to track them.

## Concurrency model

This protocol is local-first and cooperative.

Guarantees:

- file creation for messages and claims uses atomic create semantics
- ids are timestamp-prefixed for stable sorting
- records are plain JSON and can be inspected without the CLI

Non-guarantees:

- no lease expiry
- no distributed locking
- no semantic merge of overlapping glob scopes
- no real-time delivery or notification transport

Failure semantics:

- duplicate ids fail at create time and callers should retry with a new id
- stale claims remain until released by a participant or cleaned up by a human
- partial writes are minimized by whole-file JSON writes, but no transactional journal exists
- clients should ignore unknown fields and preserve existing fields they do not own when updating mutable records

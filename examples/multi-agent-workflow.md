# Example multi-agent workflow

This example assumes a project with these configured agents:

- codex
- claude
- gemini
- cline
- opencode
- openclaw

## 1. Initialize the bridge

```bash
agent-bridge init /path/to/project
```

## 2. Hand the prompt file to each agent

```bash
agent-bridge prompt-path --root /path/to/project --agent claude
agent-bridge prompt-path --root /path/to/project --agent codex
agent-bridge prompt-path --root /path/to/project --agent gemini
```

## 3. Start a work chunk

Each agent should:

1. read its prompt file
2. check inbox
3. check claims
4. check current statuses

Example:

```bash
agent-bridge inbox --root /path/to/project --agent codex
agent-bridge claims --root /path/to/project
agent-bridge status-show --root /path/to/project
```

## 4. Claim a scope before editing

```bash
agent-bridge status-set --root /path/to/project --agent codex --text "Refactoring src/auth"
agent-bridge claim --root /path/to/project --agent codex --scope "src/auth/*" --note "Refactor login and session validation"
```

## 5. Ask another agent for help

```bash
agent-bridge send \
  --root /path/to/project \
  --from codex \
  --to claude \
  --subject "Need design review" \
  --body "Please review src/auth/login.py and suggest safer error handling."
```

The receiving agent:

```bash
agent-bridge inbox --root /path/to/project --agent claude
agent-bridge show --root /path/to/project MESSAGE_ID
agent-bridge ack --root /path/to/project MESSAGE_ID --by claude
```

## 6. Release the scope

```bash
agent-bridge release --root /path/to/project CLAIM_ID
```

## Recommended team convention

- one active claim per agent when possible
- short message subjects
- bodies that contain exact file paths and asks
- status text that says what is happening now, not the whole history
- commit prompt files and config only if you want a repeatable shared workflow


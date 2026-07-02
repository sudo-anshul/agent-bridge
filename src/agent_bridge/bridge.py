from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import secrets
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any


BRIDGE_DIRNAME = ".agent-bridge"
PROTOCOL_VERSION = 1
DEFAULT_AGENTS = ["codex", "claude", "gemini", "cline", "opencode", "openclaw"]

BRIDGE_GITIGNORE = """messages/*.json
status/*.json
claims/*.json
claims/*.lock
"""

BRIDGE_README = """# Project bridge

This directory is a local coordination workspace created by `agent-bridge`.

Tracked, long-lived files:
- `config.json`
- `README.md`
- `prompts/*.md`

Ignored runtime records:
- `messages/*.json`
- `status/*.json`
- `claims/*.json`
- `claims/*.lock`

Recommended workflow:
1. Give each agent its prompt file from `prompts/`.
2. Before each work chunk, check inbox, claims, and statuses.
3. Set status before making edits.
4. Create a claim before editing a scope.
5. Acknowledge messages after reading them.
6. Release claims when done.

Command examples:
- From inside the project tree, `agent-bridge` can auto-discover `.agent-bridge`.
- From anywhere else, pass `--root /path/to/project` to every command.
"""

PROMPT_TEMPLATE = """You are {agent_name}, one of several coding agents working in the same project.

Use `.agent-bridge` as the coordination channel.

Start each work chunk like this:

1. Read `.agent-bridge/README.md`.
2. Run `agent-bridge inbox --agent {agent_name}`.
3. Run `agent-bridge claims`.
4. Run `agent-bridge status-show`.

Before changing code:

1. Run `agent-bridge status-set --agent {agent_name} --text "<what you are doing>"`.
2. Run `agent-bridge claim --agent {agent_name} --scope "<files or subsystem>" --note "<why>"`.

When you need another agent:

- Run `agent-bridge send --from {agent_name} --to <other-agent> --subject "<short summary>" --body "<exact question, files, and next step>"`.

When you receive a message:

1. Run `agent-bridge show <MESSAGE_ID>`.
2. Run `agent-bridge ack <MESSAGE_ID> --by {agent_name}`.
3. Reply through `agent-bridge send ...` if needed.

When done:

1. Update your status.
2. Release your claim with `agent-bridge release <CLAIM_ID>`.
"""


class BridgeError(RuntimeError):
    """Raised when a bridge action cannot be completed."""


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def timestamp_now() -> str:
    return utc_now().strftime("%Y%m%dT%H%M%SZ")


def slugify(text: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in text.strip())
    parts = [part for part in cleaned.split("-") if part]
    return "-".join(parts) or "item"


def normalize_agent_name(name: str) -> str:
    return slugify(name)


def prompt_filename(agent_name: str) -> str:
    return f"{normalize_agent_name(agent_name)}.md"


def status_filename(agent_name: str) -> str:
    return f"{normalize_agent_name(agent_name)}.json"


def scope_claim_filename(scope: str) -> str:
    digest = hashlib.sha256(scope.encode("utf-8")).hexdigest()[:16]
    return f"{slugify(scope)[:48]}-{digest}.lock"


def build_record_id(*parts: str) -> str:
    pieces = [timestamp_now()]
    for part in parts:
        if part:
            pieces.append(slugify(part)[:40])
    pieces.append(secrets.token_hex(3))
    return "-".join(pieces)


def dump_json(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(dump_json(data), encoding="utf-8")


def write_json_new(path: Path, data: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(dump_json(data))


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class BridgePaths:
    project_root: Path

    @property
    def root(self) -> Path:
        return self.project_root / BRIDGE_DIRNAME

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    @property
    def readme_file(self) -> Path:
        return self.root / "README.md"

    @property
    def gitignore_file(self) -> Path:
        return self.root / ".gitignore"

    @property
    def messages_dir(self) -> Path:
        return self.root / "messages"

    @property
    def claims_dir(self) -> Path:
        return self.root / "claims"

    @property
    def status_dir(self) -> Path:
        return self.root / "status"

    @property
    def prompts_dir(self) -> Path:
        return self.root / "prompts"


def resolve_project_root(root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root).expanduser().resolve()

    current = Path.cwd().resolve()
    for candidate in [current, *current.parents]:
        if (candidate / BRIDGE_DIRNAME).is_dir():
            return candidate
    raise BridgeError("Could not find .agent-bridge. Run `agent-bridge init <path>` first.")


def ensure_bridge(root: str | Path | None = None) -> BridgePaths:
    paths = BridgePaths(resolve_project_root(root))
    if not paths.root.is_dir():
        raise BridgeError(
            f"{paths.root} does not exist. Run `agent-bridge init {paths.project_root}` first."
        )
    return paths


def default_config(agents: list[str] | None = None) -> dict[str, Any]:
    agent_names = agents or list(DEFAULT_AGENTS)
    configured_agents: dict[str, Any] = {}
    for agent in agent_names:
        normalized = normalize_agent_name(agent)
        configured_agents[normalized] = make_agent_config(normalized)
    return {
        "protocol_version": PROTOCOL_VERSION,
        "created_at": iso_now(),
        "agents": configured_agents,
    }


def make_agent_config(agent_name: str) -> dict[str, Any]:
    normalized = normalize_agent_name(agent_name)
    return {
        "name": normalized,
        "prompt_file": f"{BRIDGE_DIRNAME}/prompts/{prompt_filename(normalized)}",
        "metadata": {"kind": "coding-agent"},
    }


def init_bridge(root: str | Path, agents: list[str] | None = None, force: bool = False) -> BridgePaths:
    project_root = Path(root).expanduser().resolve()
    paths = BridgePaths(project_root)

    paths.messages_dir.mkdir(parents=True, exist_ok=True)
    paths.claims_dir.mkdir(parents=True, exist_ok=True)
    paths.status_dir.mkdir(parents=True, exist_ok=True)
    paths.prompts_dir.mkdir(parents=True, exist_ok=True)

    if force or not paths.gitignore_file.exists():
        paths.gitignore_file.write_text(BRIDGE_GITIGNORE, encoding="utf-8")
    if force or not paths.readme_file.exists():
        paths.readme_file.write_text(BRIDGE_README, encoding="utf-8")

    config = default_config(agents)
    if force or not paths.config_file.exists():
        write_json(paths.config_file, config)
    else:
        config = read_json(paths.config_file)
        if agents:
            agent_map = config.setdefault("agents", {})
            for agent in agents:
                normalized = normalize_agent_name(agent)
                agent_map.setdefault(normalized, make_agent_config(normalized))
            write_json(paths.config_file, config)

    for agent_name, info in config.get("agents", {}).items():
        prompt_path = project_root / info["prompt_file"]
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        if force or not prompt_path.exists():
            prompt_text = PROMPT_TEMPLATE.format(agent_name=agent_name)
            prompt_path.write_text(prompt_text, encoding="utf-8")

    return paths


def load_config(paths: BridgePaths) -> dict[str, Any]:
    if not paths.config_file.exists():
        raise BridgeError(
            f"{paths.config_file} is missing. Re-run `agent-bridge init {paths.project_root}`."
        )
    return read_json(paths.config_file)


def list_agents(paths: BridgePaths) -> list[dict[str, Any]]:
    config = load_config(paths)
    items: list[dict[str, Any]] = []
    for _, info in sorted(config.get("agents", {}).items()):
        prompt = paths.project_root / info["prompt_file"]
        items.append(
            {
                "name": info["name"],
                "prompt_file": str(prompt),
                "metadata": info.get("metadata", {}),
            }
        )
    return items


def get_prompt_path(paths: BridgePaths, agent_name: str) -> Path:
    config = load_config(paths)
    normalized = normalize_agent_name(agent_name)
    agent = config.get("agents", {}).get(normalized)
    if agent is None:
        raise BridgeError(f"Agent '{agent_name}' is not defined in {paths.config_file}.")
    return paths.project_root / agent["prompt_file"]


def create_message(
    paths: BridgePaths,
    from_agent: str,
    to_agent: str,
    subject: str,
    body: str,
) -> str:
    record_id = build_record_id(from_agent, "to", to_agent, subject)
    payload = {
        "id": record_id,
        "kind": "message",
        "from": normalize_agent_name(from_agent),
        "to": normalize_agent_name(to_agent),
        "subject": subject,
        "body": body,
        "created_at": iso_now(),
        "status": "unread",
        "acknowledged_by": None,
        "acknowledged_at": None,
    }
    write_json_new(paths.messages_dir / f"{record_id}.json", payload)
    return record_id


def list_messages(paths: BridgePaths, agent_name: str | None = None, include_read: bool = False) -> list[dict[str, Any]]:
    normalized = normalize_agent_name(agent_name) if agent_name else None
    results: list[dict[str, Any]] = []
    for path in sorted(paths.messages_dir.glob("*.json"), reverse=True):
        record = read_json(path)
        if normalized and record["to"] != normalized:
            continue
        if not include_read and record["status"] == "read":
            continue
        results.append(record)
    return results


def find_record(directory: Path, record_id: str) -> Path:
    exact = directory / f"{record_id}.json"
    if exact.exists():
        return exact
    matches = sorted(directory.glob(f"{record_id}*.json"))
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise BridgeError(
            f"Multiple records match '{record_id}': {', '.join(path.stem for path in matches)}"
        )
    raise BridgeError(f"No record found for id '{record_id}'.")


def show_message(paths: BridgePaths, record_id: str) -> dict[str, Any]:
    return read_json(find_record(paths.messages_dir, record_id))


def acknowledge_message(paths: BridgePaths, record_id: str, by_agent: str) -> dict[str, Any]:
    path = find_record(paths.messages_dir, record_id)
    record = read_json(path)
    record["status"] = "read"
    record["acknowledged_by"] = normalize_agent_name(by_agent)
    record["acknowledged_at"] = iso_now()
    write_json(path, record)
    return record


def set_status(paths: BridgePaths, agent_name: str, text: str) -> dict[str, Any]:
    record = {
        "kind": "status",
        "agent": normalize_agent_name(agent_name),
        "updated_at": iso_now(),
        "text": text,
    }
    write_json(paths.status_dir / status_filename(agent_name), record)
    return record


def list_statuses(paths: BridgePaths) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for path in sorted(paths.status_dir.glob("*.json")):
        results.append(read_json(path))
    return results


def create_claim(paths: BridgePaths, agent_name: str, scope: str, note: str = "") -> str:
    normalized_agent = normalize_agent_name(agent_name)
    lock_path = paths.claims_dir / scope_claim_filename(scope)

    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        for claim in list_claims(paths, include_released=False):
            if claim["scope"] == scope:
                raise BridgeError(
                    f"Scope '{scope}' is already claimed by {claim['agent']} ({claim['id']})."
                )
        raise BridgeError(f"Scope '{scope}' is already claimed.")

    try:
        os.close(lock_fd)
        record_id = build_record_id(agent_name, scope)
        record = {
            "id": record_id,
            "kind": "claim",
            "agent": normalized_agent,
            "scope": scope,
            "note": note,
            "created_at": iso_now(),
            "status": "active",
            "released_at": None,
        }
        write_json_new(paths.claims_dir / f"{record_id}.json", record)
        return record_id
    except Exception:
        with suppress(FileNotFoundError):
            lock_path.unlink()
        raise


def list_claims(paths: BridgePaths, include_released: bool = False) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for path in sorted(paths.claims_dir.glob("*.json"), reverse=True):
        record = read_json(path)
        if not include_released and record["status"] != "active":
            continue
        results.append(record)
    return results


def release_claim(paths: BridgePaths, claim_id: str) -> dict[str, Any]:
    path = find_record(paths.claims_dir, claim_id)
    record = read_json(path)
    record["status"] = "released"
    record["released_at"] = iso_now()
    write_json(path, record)
    lock_path = paths.claims_dir / scope_claim_filename(record["scope"])
    with suppress(FileNotFoundError):
        lock_path.unlink()
    return record

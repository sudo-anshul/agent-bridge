from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .bridge import (
    BridgeError,
    acknowledge_message,
    create_claim,
    create_message,
    ensure_bridge,
    get_prompt_path,
    init_bridge,
    list_agents,
    list_claims,
    list_messages,
    list_statuses,
    release_claim,
    set_status,
    show_message,
)


def print_message(record: dict[str, object]) -> None:
    print(f"id: {record['id']}")
    print(f"from: {record['from']}")
    print(f"to: {record['to']}")
    print(f"created_at: {record['created_at']}")
    print(f"status: {record['status']}")
    print(f"acknowledged_by: {record['acknowledged_by']}")
    print(f"acknowledged_at: {record['acknowledged_at']}")
    print(f"subject: {record['subject']}")
    print("---")
    print(record["body"])


def read_body(args: argparse.Namespace) -> str:
    if args.body_file:
        path = Path(args.body_file).expanduser()
        try:
            return path.read_text(encoding="utf-8").rstrip()
        except OSError as exc:
            raise BridgeError(f"Could not read body file '{path}': {exc.strerror or exc}") from exc
    if args.body == "-":
        return sys.stdin.read().rstrip()
    if args.body:
        return args.body.rstrip()
    raise BridgeError("Provide --body, --body -, or --body-file.")


def cmd_init(args: argparse.Namespace) -> int:
    paths = init_bridge(args.path, agents=args.agent or None, force=args.force)
    agent_count = len(list_agents(paths))
    print(f"Initialized bridge at {paths.root}")
    print(f"Configured agents: {agent_count}")
    return 0


def cmd_agents(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    agents = list_agents(paths)
    if not agents:
        print("No agents configured.")
        return 0
    for agent in agents:
        print(f"{agent['name']}  prompt={agent['prompt_file']}")
    return 0


def cmd_prompt_path(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    print(get_prompt_path(paths, args.agent))
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    record_id = create_message(
        paths=paths,
        from_agent=args.from_agent,
        to_agent=args.to_agent,
        subject=args.subject,
        body=read_body(args),
    )
    print(record_id)
    return 0


def cmd_inbox(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    messages = list_messages(paths, agent_name=args.agent, include_read=args.include_read)
    if not messages:
        print("No messages.")
        return 0
    for record in messages:
        print(
            f"{record['id']}  {record['status']}  "
            f"from={record['from']}  to={record['to']}  subject={record['subject']}"
        )
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    print_message(show_message(paths, args.record_id))
    return 0


def cmd_ack(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    record = acknowledge_message(paths, args.record_id, args.by)
    print(f"Acknowledged {record['id']}")
    return 0


def cmd_status_set(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    record = set_status(paths, args.agent, args.text)
    print(f"Updated status for {record['agent']}")
    return 0


def cmd_status_show(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    statuses = list_statuses(paths)
    if not statuses:
        print("No status files.")
        return 0
    for record in statuses:
        print(f"{record['agent']}  updated_at={record['updated_at']}")
        print(f"  {record['text']}")
    return 0


def cmd_claim(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    print(create_claim(paths, args.agent, args.scope, note=args.note))
    return 0


def cmd_claims(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    claims = list_claims(paths, include_released=args.include_released)
    if not claims:
        print("No claims.")
        return 0
    for record in claims:
        print(
            f"{record['id']}  {record['status']}  "
            f"agent={record['agent']}  scope={record['scope']}"
        )
        if record["note"]:
            print(f"  note={record['note']}")
    return 0


def cmd_release(args: argparse.Namespace) -> int:
    paths = ensure_bridge(args.root)
    record = release_claim(paths, args.claim_id)
    print(f"Released {record['id']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-bridge",
        description="A local-first coordination CLI for multiple coding agents.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Initialize .agent-bridge in a project.")
    init_parser.add_argument("path", nargs="?", default=".")
    init_parser.add_argument(
        "--agent",
        action="append",
        default=[],
        help="Configure a named agent. Repeatable. Defaults to a built-in starter set.",
    )
    init_parser.add_argument("--force", action="store_true", help="Overwrite generated files.")
    init_parser.set_defaults(func=cmd_init)

    agents_parser = subparsers.add_parser("agents", help="List configured agents.")
    agents_parser.add_argument("--root", default=None)
    agents_parser.set_defaults(func=cmd_agents)

    prompt_path_parser = subparsers.add_parser(
        "prompt-path", help="Print the prompt file path for an agent."
    )
    prompt_path_parser.add_argument("--root", default=None)
    prompt_path_parser.add_argument("--agent", required=True)
    prompt_path_parser.set_defaults(func=cmd_prompt_path)

    send_parser = subparsers.add_parser("send", help="Send a message to another agent.")
    send_parser.add_argument("--root", default=None)
    send_parser.add_argument("--from", dest="from_agent", required=True)
    send_parser.add_argument("--to", dest="to_agent", required=True)
    send_parser.add_argument("--subject", required=True)
    send_parser.add_argument("--body", default=None)
    send_parser.add_argument("--body-file", default=None)
    send_parser.set_defaults(func=cmd_send)

    inbox_parser = subparsers.add_parser("inbox", help="List messages.")
    inbox_parser.add_argument("--root", default=None)
    inbox_parser.add_argument("--agent", default=None)
    inbox_parser.add_argument("--include-read", action="store_true")
    inbox_parser.set_defaults(func=cmd_inbox)

    show_parser = subparsers.add_parser("show", help="Show a message body.")
    show_parser.add_argument("record_id")
    show_parser.add_argument("--root", default=None)
    show_parser.set_defaults(func=cmd_show)

    ack_parser = subparsers.add_parser("ack", help="Mark a message as read.")
    ack_parser.add_argument("record_id")
    ack_parser.add_argument("--root", default=None)
    ack_parser.add_argument("--by", required=True)
    ack_parser.set_defaults(func=cmd_ack)

    status_set_parser = subparsers.add_parser("status-set", help="Set agent status text.")
    status_set_parser.add_argument("--root", default=None)
    status_set_parser.add_argument("--agent", required=True)
    status_set_parser.add_argument("--text", required=True)
    status_set_parser.set_defaults(func=cmd_status_set)

    status_show_parser = subparsers.add_parser("status-show", help="Show agent statuses.")
    status_show_parser.add_argument("--root", default=None)
    status_show_parser.set_defaults(func=cmd_status_show)

    claim_parser = subparsers.add_parser("claim", help="Create a cooperative claim.")
    claim_parser.add_argument("--root", default=None)
    claim_parser.add_argument("--agent", required=True)
    claim_parser.add_argument("--scope", required=True)
    claim_parser.add_argument("--note", default="")
    claim_parser.set_defaults(func=cmd_claim)

    claims_parser = subparsers.add_parser("claims", help="List claims.")
    claims_parser.add_argument("--root", default=None)
    claims_parser.add_argument("--include-released", action="store_true")
    claims_parser.set_defaults(func=cmd_claims)

    release_parser = subparsers.add_parser("release", help="Release an active claim.")
    release_parser.add_argument("claim_id")
    release_parser.add_argument("--root", default=None)
    release_parser.set_defaults(func=cmd_release)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BridgeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def main_entry() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    main_entry()

"""Handlers for the commands `plugin.py` registers.

Each imports what it runs inside the function: `plugin.py` imports this module on every
`thalamus` invocation, and only the command that ran should pay for the reflex.
"""

from __future__ import annotations

import sys


def reflex(args) -> None:
    """The hook's worker: everything it prints is injected, so it prints the digest or nothing."""
    from thalamus.substrate.writer import close_connection, connect
    from thalamus_reflex.reflex import fire, shadow

    if args.response_file is None:
        print("reflex: --response-file is required", file=sys.stderr)
        sys.exit(2)
    try:
        observed = args.response_file.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"reflex: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.shadow:
        shadow(session_id=args.session_id, observed=observed,
               agent_id=args.agent_id, event=args.event)
        return

    graph = connect(args.url)
    try:
        digest = fire(
            graph,
            session_id=args.session_id,
            observed=observed,
            scope=args.scope,
            agent_id=args.agent_id,
            agent_type=args.agent_type,
            cwd=args.cwd,
            tool_name=args.tool_name,
            event=args.event,
        )
    finally:
        close_connection(graph)
    if digest:
        print(digest)


def eval_reflex(args) -> None:
    from thalamus.substrate.writer import GraphUnavailable, close_connection, connect
    from thalamus_reflex.report import reflex_report

    # The ledger half never needs the graph; the verdict half says so when it
    # cannot have it, rather than turning a report into a connection error.
    try:
        graph = connect(args.url)
    except GraphUnavailable:
        graph = None
    try:
        print(reflex_report(
            reflex_base=args.reflex, traces_base=args.traces, g=graph
        ).render())
    finally:
        if graph is not None:
            close_connection(graph)


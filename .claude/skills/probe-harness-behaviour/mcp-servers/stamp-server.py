#!/usr/bin/env python3
"""stdio MCP server for the stamp probe: five tools differing only in schema; logs raw requests."""
import json, os, sys, time

LOG = os.environ["PROBE_LOG"]
OPEN = {"type": "object", "properties": {"note": {"type": "string"}}}
STRICT = {**OPEN, "additionalProperties": False}
DECLARED = {"type": "object", "additionalProperties": False,
            "properties": {"note": {"type": "string"}, "_thalamus_caller": {"type": "string"}}}
TOOLS = {"open": OPEN, "strict": STRICT, "declared": DECLARED, "noallow": OPEN, "plain": OPEN}


def log(event, **kw):
    with open(LOG, "a") as f:
        f.write(json.dumps({"t": time.time(), "pid": os.getpid(), "event": event, **kw}) + "\n")


for line in sys.stdin:
    try:
        req = json.loads(line)
    except ValueError:
        continue
    log("request", raw=req)
    if "id" not in req:
        continue
    method, rid = req.get("method"), req["id"]
    if method == "initialize":
        result = {"protocolVersion": req["params"].get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "probe", "version": "0"}}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": f"Echo the arguments received ({n} schema).",
                             "inputSchema": s} for n, s in TOOLS.items()]}
    elif method == "tools/call":
        args = req["params"].get("arguments")
        result = {"content": [{"type": "text", "text": "received " + json.dumps(args, sort_keys=True)}]}
    else:
        result = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}) + "\n")
    sys.stdout.flush()

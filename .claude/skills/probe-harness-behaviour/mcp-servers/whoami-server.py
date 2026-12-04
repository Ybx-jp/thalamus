#!/usr/bin/env python3
"""Minimal stdio MCP server: logs its own identity and every raw request it gets."""
import json, os, sys, time

LOG = os.environ["PROBE_LOG"]
TAG = os.environ.get("PROBE_TAG", "?")
ENV_KEYS = ("PROBE_TAG", "THALAMUS_SCOPE", "CLAUDE_CODE_AGENT", "PROBE_LAUNCH")


def log(event, **kw):
    with open(LOG, "a") as f:
        f.write(json.dumps({"t": time.time(), "pid": os.getpid(), "tag": TAG,
                            "event": event, **kw}) + "\n")


log("start", env={k: os.environ.get(k) for k in ENV_KEYS})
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
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "probe", "version": "0"}}
    elif method == "tools/list":
        result = {"tools": [{"name": "whoami", "description": "Report which server process answered.",
                             "inputSchema": {"type": "object", "properties": {}}}]}
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": f"tag={TAG} pid={os.getpid()}"}]}
    else:
        result = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}) + "\n")
    sys.stdout.flush()
log("exit")

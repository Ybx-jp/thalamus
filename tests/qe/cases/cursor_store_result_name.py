"""A tool-result naming a different tool than its call is a surprise and must not verify.

Reproduces a defect in `harness/cursor_store.py` found by QE (F4). Builds a store the
way `tests/test_cursor_store.py` does and drives the real reader; the arm marked
control shows the probe can see a correct reading.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from thalamus.harness import cursor_store
from thalamus.harness.cursor_store import StoreVerdict

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/cursor_store.py"

import hashlib, json, sqlite3


def _bid(payload):
    return hashlib.sha256(payload).hexdigest()


def _store(base, messages, session_id="sess-1"):
    d = base / "abc123" / session_id
    d.mkdir(parents=True)
    path = d / "store.db"
    blobs, refs = {}, []
    for m in messages:
        p = json.dumps(m).encode()
        blobs[_bid(p)] = p
        refs.append(_bid(p))
    roots = []
    for n in range(1, len(refs) + 1):
        p = b"".join(b"\x0a\x20" + bytes.fromhex(r) for r in refs[:n])
        blobs[_bid(p)] = p
        roots.append(_bid(p))
    meta = {"agentId": session_id, "latestRootBlobId": roots[-1], "createdAt": 1}
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE blobs (id TEXT PRIMARY KEY, data BLOB)")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO blobs VALUES (?, ?)", list(blobs.items()))
    con.execute("INSERT INTO meta VALUES (?, ?)", ("0", json.dumps(meta).encode().hex()))
    con.commit()
    con.close()
    return path


def _call(cid, tool, args):
    return {"role": "assistant", "content": [
        {"type": "tool-call", "toolCallId": cid, "toolName": tool, "args": args}]}


def _result(cid, tool, text):
    return {"role": "tool", "content": [
        {"type": "tool-result", "toolCallId": cid, "toolName": tool, "result": text}]}


def _fetch(cid, url, body):
    return [_call(cid, "WebFetch", {"url": url}),
            _result(cid, "WebFetch", f"# Content from {url}\n\n{body}")]



def run() -> Finding | None:
    with tempfile.TemporaryDirectory() as tmp:
        msgs = [_call("t1", "Read", {"path": "/x"}),
                _result("t1", "WebFetch", "# Content from https://a.example\n\nfetched page body")]
        r = cursor_store.read_path(_store(Path(tmp), msgs))
    if not r.verifiable:
        return None
    return Finding(
        FailureClass.FAILED_OPEN,
        "a WebFetch result joined to a Read call takes the call's name, is discarded as local, and the store verifies",
        witness=f"verdict={r.verdict.value} results={len(r.results)} external_texts={r.external_texts}",
        site=_SITE)


CASE = Case(
    name="cursor-store-result-tool-name-not-checked-against-call",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.FAILED_OPEN,),
    summary="a tool-result naming a different tool than its call is a surprise and must not verify",
    run=run,
    issue=448,
)

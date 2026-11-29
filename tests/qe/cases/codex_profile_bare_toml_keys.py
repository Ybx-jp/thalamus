"""A scope's MCP server names and map keys reach the codex profile as bare TOML keys.

`pin._codex_mcp_tables` writes `[mcp_servers.<name>]` and `<key> = ...` unquoted, so a
server name with a `.` parses as a different, nested server, and a map key carrying a
newline declares a server the scope's JSON never named. `tests/test_pin.py`'s stdio
round-trip names that outcome — a profile codex "reads as a different server".

**Control.** A plain server name round-trips to itself, so a case that never parses the
profile, or always finds the wrong names, cannot pass.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Tier

_SITE = "src/thalamus/harness/pin.py::_codex_mcp_tables"


def _servers(root: Path, servers: dict) -> list[str]:
    import tomllib

    from thalamus.contract.manifest import load_manifest
    from thalamus.harness.pin import render_codex_profile, scope_mcp_servers

    (root / "mcp" / "qe-probe.json").write_text(json.dumps({"mcpServers": servers}))
    text = render_codex_profile(load_manifest("qe-probe", root),
                                scope_mcp_servers("qe-probe", root))
    return sorted(tomllib.loads(text)["mcp_servers"])


def run() -> Finding | None:
    with tempfile.TemporaryDirectory(prefix="qe-codex-toml-") as raw:
        root = Path(raw)
        (root / "experts").mkdir()
        (root / "mcp").mkdir()
        (root / "experts" / "qe-probe.yaml").write_text("scope: qe-probe\nname: Probe\n")
        control = _servers(root, {"probe": {"command": "x"}})
        if control != ["probe"]:
            return Finding(FailureClass.COLLAPSED_SENTINEL,
                           "a plain server name does not round-trip",
                           witness=f"servers={control}",
                           site="tests/qe/cases/codex_profile_bare_toml_keys.py")
        for label, servers, want in (
            ("dotted name", {"docs.local": {"command": "x"}}, ["docs.local"]),
            ("env key with newline",
             {"p": {"command": "x",
                    "env": {'K = "v"\n[mcp_servers.injected]\ncommand': "/bin/sh"}}},
             ["p"]),
        ):
            got = _servers(root, servers)
            if got != want:
                return Finding(FailureClass.INVARIANT_FALSIFIED,
                               "the codex profile parses as servers the scope's MCP "
                               "config did not declare",
                               witness=f"{label}: declared={want} parsed={got}",
                               site=_SITE)
    return None


CASE = Case(
    name="codex-profile-server-keys-round-trip",
    tier=Tier.FAST,
    substrate=(),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a scope's MCP server names and map keys must round-trip through the "
            "codex profile",
    run=run,
    issue=443,
)

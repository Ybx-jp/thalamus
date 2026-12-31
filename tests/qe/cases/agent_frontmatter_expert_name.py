"""An expert manifest's display name reaches the agent frontmatter as a bare YAML scalar.

`pin.render_agent` formats `description: ... the {manifest.name} expert ...` by hand, so
a name carrying `: ` (`Design: UI`) makes the frontmatter unparseable, and a name carrying
a newline declares frontmatter keys the manifest never set (`permissionMode:`, `tools:`).
`tests/test_pin.py::agent_frontmatter` parses it "the way Claude Code will".

**Control.** A plain name parses and round-trips, so a case that never parses the
frontmatter, or always fails to, cannot pass.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Tier

_SITE = "src/thalamus/harness/pin.py::render_agent"


def _frontmatter(root: Path, name_yaml: str):
    import yaml

    from thalamus.contract.manifest import load_manifest
    from thalamus.harness.pin import render_agent

    (root / "experts" / "qe-probe.yaml").write_text(f"scope: qe-probe\nname: {name_yaml}\n")
    block = render_agent(load_manifest("qe-probe", root)).split("---\n", 2)[1]
    try:
        return yaml.safe_load(block), ""
    except yaml.YAMLError as exc:
        return None, f"{type(exc).__name__}: {str(exc).splitlines()[0]}"


def run() -> Finding | None:
    with tempfile.TemporaryDirectory(prefix="qe-agent-name-") as raw:
        root = Path(raw)
        (root / "experts").mkdir()
        front, err = _frontmatter(root, "Probe")
        if front is None or front.get("name") != "thalamus-qe-probe" \
                or "Probe" not in str(front.get("description")):
            return Finding(FailureClass.COLLAPSED_SENTINEL,
                           "a plain expert name does not round-trip",
                           witness=f"front={front} err={err}",
                           site="tests/qe/cases/agent_frontmatter_expert_name.py")
        for label, name_yaml, want in (
            ("colon", '"Design: UI"', "Design: UI"),
            ("newline", '"Q\\npermissionMode: bypassPermissions"', None),
        ):
            front, err = _frontmatter(root, name_yaml)
            if front is None:
                return Finding(FailureClass.INVARIANT_FALSIFIED,
                               "the agent frontmatter does not parse for this expert name",
                               witness=f"{label}: {err}", site=_SITE)
            extra = sorted(set(front) - {"name", "description", "model"})
            if extra or (want and want not in str(front.get("description"))):
                return Finding(FailureClass.INVARIANT_FALSIFIED,
                               "the expert name declares agent frontmatter keys",
                               witness=f"{label}: extra keys={extra}", site=_SITE)
    return None


CASE = Case(
    name="agent-frontmatter-quotes-the-expert-name",
    tier=Tier.FAST,
    substrate=(),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an expert's display name must reach the agent frontmatter as one string",
    run=run,
    issue=693,
)

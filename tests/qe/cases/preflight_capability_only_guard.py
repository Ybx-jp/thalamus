"""The guards-armed check on a scope whose only boundary is a denied tool family.

`role-guard.sh` enforces a manifest's `deny_tools` for the claude-artifacts connector
and for `Bash`/`Monitor` (it denies both, measured by handing it the call). A scope
whose `capability_boundary` declares only one of those therefore has a boundary to
enforce, and with no `role-guard.sh` wired the preflight must not report it armed.

Positive control: the same scope denying `Artifact` instead is reported unarmed, so a
pass on the rows below is not the check passing everything.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_ROOT = Path(__file__).resolve().parents[3]
_SITE = "src/thalamus/harness/preflight.py::forbidden_call"


def _check(deny: list[str]):
    import yaml  # noqa: PLC0415

    from thalamus.harness import preflight  # noqa: PLC0415

    manifest = yaml.safe_load((_ROOT / "config/experts/qe.yaml").read_text())
    manifest["scope"] = "caponly"
    manifest.pop("write_boundary", None)
    manifest["capability_boundary"] = {"deny_tools": deny}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "config"
        (root / "experts").mkdir(parents=True)
        (root / "experts" / "caponly.yaml").write_text(yaml.safe_dump(manifest))
        return preflight.check_guards("caponly", [], {}, "", root)


def run() -> Finding | None:
    control = _check(["Artifact"])
    if control.ok is not False:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control failed: a scope denying Artifact with no guard wired was "
                       "not reported unarmed", f"ok={control.ok} {control.detail}", _SITE)
    passed = []
    for deny in (["mcp__claude-artifacts__*"], ["Bash"]):
        check = _check(deny)
        if check.ok is True:
            passed.append(f"deny_tools={deny}: ok=True {check.detail}")
    if passed:
        return Finding(FailureClass.FAILED_OPEN,
                       "guards armed passes with no role-guard.sh wired for a scope whose "
                       "only boundary role-guard.sh enforces",
                       "; ".join(passed), _SITE)
    return None


CASE = Case(name="preflight-capability-only-scope-is-probed", tier=Tier.FAST,
            substrate=(Substrate.HERMETIC,),
            classes=(FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL),
            summary="a scope bounded only by a denied connector or Bash is not passed as "
                    "having no boundary", run=run, issue=519)

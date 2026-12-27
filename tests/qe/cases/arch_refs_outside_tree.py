"""A path-with-line citation in comment prose must be judged against the tree, not the disk.

`references.py`'s own docstring sets the question: a cited name is one "the tree either
holds ... or it does not". `_PATH_LINE` admits `..` segments, so `_resolve_path` drops a
candidate whose `..` segments leave the repo. Without that, `src/../../outside/secret.md:3`
would read a file beside the checkout, count its lines, and report the count back. The
control is the same citation pointed inside the tree, which must still resolve.

**Shown red.** Remove the `_in_tree(repo, candidate) and` test from the search-root loop of
`_resolve_path`: the case reports both outside citations judged against the outside file.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier


def run() -> Finding | None:
    from thalamus_arch import references as refs  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        repo = root / "repo"
        (repo / "src" / "mod").mkdir(parents=True)
        (repo / "src" / "mod" / "inside.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
        outside = root / "outside"
        outside.mkdir()
        (outside / "secret.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
        (repo / "src" / "m.py").write_text(
            "# see src/mod/inside.md:3 for details\n"
            "# see src/../../outside/secret.md:3 for details\n"
            "# see src/../../outside/secret.md:9 for details\n",
            encoding="utf-8",
        )
        report = refs.census(repo, refs.ReferencePolicy(enabled=True, roots=("src",)))
        rows = {r.target: (r.status, r.detail) for r in report.references}

    # CONTROL: an in-tree citation still resolves, so a fix cannot pass by resolving nothing.
    if rows.get("src/mod/inside.md:3", ("",))[0] != refs.RESOLVED:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="an in-tree path-with-line citation no longer resolves",
            witness=f"rows={rows!r}",
            site="packages/thalamus-arch/src/thalamus_arch/references.py:_resolve_path",
        )
    leaked = sorted(
        f"{target} -> {status} {detail!r}"
        for target, (status, detail) in rows.items()
        if target.startswith("src/../") and (status == refs.RESOLVED or "lines" in detail)
    )
    if leaked:
        return Finding(
            failure_class=FailureClass.BOUNDARY_LEAK,
            summary="a citation with `..` segments resolves against a file outside the "
                    "scanned tree and reports that file's line count",
            witness="outside-tree citation judged: " + "; ".join(leaked),
            site="packages/thalamus-arch/src/thalamus_arch/references.py:_resolve_path",
        )
    return None


CASE = Case(
    name="arch-refs-resolve-outside-tree",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="A path-with-line citation resolves only against files inside the scanned tree.",
    run=run,
    issue=491,
    fixed=True,
)

"""`artifact_paths.plan` must not project a file that lives in another checkout onto the
checkout of the session that touched it.

Issue #568. `plan()` resolves an absolute identifier against the checkout registry, and
anchors every other spelling to the one `repo_root` all its touching sessions share
(`anchor_from_touches`). A relative identifier is anchored that way on purpose: the
touching session's checkout is the only evidence a relative spelling carries. But the
same fall-through takes an identifier that is not repo-relative at all, one starting with
`~/`, and a relative path naming a file that exists only in a different checkout, and
stamps both with the touching session's repo. The Artifact then reads as a file of
repository A that sits at a path A does not have, and two repositories' files merge into
one `(repo, path)` group whenever their relative paths coincide.

Fixture: two real checkouts on disk, A and B. A holds `src/a/x.py`; B holds `src/b/x.py`.
Only sessions whose `repo_root` is A (proven by `cwd`) touch the artifacts, served to
`plan()` through a traversal stub that answers its two queries (the registry and the
artifact rows). The stub stands in for the graph; `plan()` and `relativize` run unchanged.

- Control: the relative identifier `src/a/x.py`, which exists in A, projects to
  `(A, "src/a/x.py")`. If it does not, the stub or the anchoring is broken and the
  findings below say nothing.
- Control: the absolute identifier of B's file, with B in the registry, projects to B.
- Defect 1: `~/code/B/src/b/x.py`, a home-relative spelling of B's file, touched only by A
  sessions, must not come out as repo A.
- Defect 2: `src/b/x.py`, relative, exists in B and not in A, touched only by A sessions,
  must not come out as repo A at a path A does not contain.

Hermetic: temporary directories and an in-process stub, no graph and no home directory.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/substrate/artifact_paths.py::plan"
_SELF = "tests/qe/cases/artifact_projection_foreign_checkout.py"


class _Graph:
    """Answers the two queries `plan()` issues: the registry's and the artifacts'."""

    def __init__(self, sessions, artifacts):
        self._sessions = sessions
        self._artifacts = artifacts
        self._keys = ()

    def V(self):
        return self

    def has_label(self, _label):
        return self

    def has(self, *_a, **_k):
        return self

    def project(self, *keys):
        self._keys = keys
        return self

    def by(self, *_a, **_k):
        return self

    def to_list(self):
        if self._keys == ("root", "evidence"):
            return self._sessions
        return self._artifacts


def run() -> Finding | None:
    from thalamus.substrate import artifact_paths  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root_a, root_b = base / "A", base / "B"
        for root, rel in ((root_a, "src/a/x.py"), (root_b, "src/b/x.py")):
            (root / rel).parent.mkdir(parents=True)
            (root / rel).write_text("x = 1\n")

        in_a = "src/a/x.py"
        foreign_relative = "src/b/x.py"
        foreign_home = "~/code/B/src/b/x.py"
        foreign_absolute = str(root_b / "src/b/x.py")

        touched_by_a = [str(root_a)]
        sessions = [
            {"root": str(root_a), "evidence": "cwd"},
            {"root": str(root_b), "evidence": "cwd"},
        ]
        identifiers = [in_a, foreign_relative, foreign_home, foreign_absolute]
        artifacts = [
            {"vid": f"v{i}", "identifier": ident,
             "roots": [] if ident == foreign_absolute else touched_by_a}
            for i, ident in enumerate(identifiers)
        ]
        result = artifact_paths.plan(_Graph(sessions, artifacts))
        got = {p.identifier: (p.repo, p.path) for p in result.projections}

        if got.get(in_a) != ("A", in_a):
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="positive control failed: a relative path that exists in A, "
                        "touched only by A sessions, did not project to (A, path), so "
                        "the fixture cannot show the foreign-checkout defect",
                witness=f"projections={got!r}",
                site=_SELF,
            )
        if got.get(foreign_absolute) != ("B", "src/b/x.py"):
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="positive control failed: the absolute path of B's file did "
                        "not project to (B, src/b/x.py) with B in the registry",
                witness=f"projections={got!r}",
                site=_SELF,
            )

        misplaced = {ident: got[ident] for ident in (foreign_home, foreign_relative)
                     if got[ident][0] == "A"}
        if misplaced:
            return Finding(
                failure_class=FailureClass.INVARIANT_FALSIFIED,
                summary=(
                    "artifact_paths.plan projects a file that lives in another "
                    "checkout onto the repo of the session that touched it: a "
                    "home-relative identifier and a relative path absent from the "
                    "touching checkout both fall through relativize and are anchored to "
                    "that session's repo_root"
                ),
                witness=(
                    f"checkouts A and B, A holds {in_a!r}, B holds {foreign_relative!r}; "
                    f"touched only by A sessions, plan() gave {misplaced!r}. "
                    f"Controls: {in_a!r} -> {got[in_a]!r}, the absolute path of B's "
                    f"file -> {got[foreign_absolute]!r}"
                ),
                site=_SITE,
            )
    return None


CASE = Case(
    name="artifact-projection-keeps-foreign-checkout-files-out-of-touching-repo",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a file of another checkout, spelled home-relative or repo-relative, must "
            "not be projected onto the repo of the session that touched it",
    run=run,
    issue=568,
    fixed=False,
)

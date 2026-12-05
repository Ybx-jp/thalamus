"""The read view's call rows cut the working directory out of the middle of a path.

`shorten` exists to drop the working directory from a tool summary, but it replaces
`<cwd>/` wherever it occurs, so a path that merely contains that text further in
(`/mnt/backup/repo/a.py` under cwd `/repo`) is spliced into one that does not exist
(`/mnt/backupa.py`). Call rows and media captions both go through it.

**Control.** A path under the working directory is still shortened.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/transcript.py::shorten"


def run() -> Finding | None:
    from thalamus_console import transcript as tr

    control = tr.shorten("Edit /repo/a.py", "/repo")
    if control != "Edit a.py":
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a path under the working directory was not shortened",
            witness=f"control {control!r}",
            site=_SITE,
        )
    got = tr.shorten("Read /mnt/backup/repo/a.py", "/repo")
    if got == "Read /mnt/backup/repo/a.py":
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a path outside the working directory was cut",
        witness=f"shortened={got!r}",
        site=_SITE,
    )


CASE = Case(
    name="console-shorten-cuts-cwd-inside-other-path",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="shorten drops only the working directory, never text inside another path",
    run=run,
    issue=539,
)

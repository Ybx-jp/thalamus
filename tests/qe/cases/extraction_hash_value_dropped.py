"""A bare value opening on `#` is lost whenever the rest of the extraction parses.

`_requote_scalars` quotes a value that opens on a reserved indicator, and its docstring
says a leading `#` "starts a comment that swallows the value into `None` without
erroring at all ... so the value is quoted rather than lost". `parse_extraction` only
reaches that repair after the raw text fails to parse, and a `#` never fails: the
identity pass succeeds and returns the None. e08a09a's test passes because the same
document also carries `@supports` and `!important`, which do fail and pull the repair in.

**Control.** The same `#` value beside an `@` value is repaired, so the probe can see a
repair when one runs.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/extraction.py::parse_extraction"

_DOC = (
    "summary: Merged the release branch\n"
    "decisions:\n"
    "  - description: {first}\n"
    "    rationale: Keeps history linear\n"
    "    outcome: #42 merged cleanly\n"
)


def run() -> Finding | None:
    from thalamus.harness import extraction

    control = extraction.parse_extraction(_DOC.format(first="@main is squash-only"))
    if control["decisions"][0].get("outcome") != "#42 merged cleanly":
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a failing document did not get its `#` value requoted",
            witness=f"control outcome={control['decisions'][0].get('outcome')!r}",
            site=_SITE,
        )
    data = extraction.parse_extraction(_DOC.format(first="Merge by squash"))
    outcome = data["decisions"][0].get("outcome")
    if outcome == "#42 merged cleanly":
        return None
    return Finding(
        failure_class=FailureClass.DOC_CODE_DRIFT,
        summary="a `#`-led value parses to None when nothing else in the document fails",
        witness=f"outcome={outcome!r}",
        site=_SITE,
    )


CASE = Case(
    name="extraction-hash-led-value-parses-to-none",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.DOC_CODE_DRIFT, FailureClass.COLLAPSED_SENTINEL),
    summary="a bare `#`-led extraction value is quoted rather than lost",
    run=run,
    issue=459,
)

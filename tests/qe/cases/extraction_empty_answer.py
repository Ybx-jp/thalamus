"""An empty extraction answer dies on an unbound local instead of `ExtractionError`.

`parse_extraction` raises `ExtractionError("unparseable extraction YAML: {last}")` when
no repair produced data, but an empty document parses cleanly to None on the first
pass, so `last` was never bound and the raise itself fails with `UnboundLocalError`.
The bootstrap loop prints that as the extraction's failure reason.

**Control.** A non-mapping answer is refused with `ExtractionError`, so the probe can
tell the intended refusal from the crash.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/extraction.py::parse_extraction"


def run() -> Finding | None:
    from thalamus.harness import extraction

    try:
        extraction.parse_extraction("- just a list\n")
    except extraction.ExtractionError:
        pass
    except Exception as exc:  # noqa: BLE001
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a non-mapping answer was not refused with ExtractionError",
            witness=f"control {type(exc).__name__}: {exc}",
            site=_SITE,
        )
    try:
        extraction.parse_extraction("")
    except extraction.ExtractionError:
        return None
    except Exception as exc:  # noqa: BLE001
        return Finding(
            failure_class=FailureClass.INVARIANT_FALSIFIED,
            summary="an empty answer raises something other than ExtractionError",
            witness=f"{type(exc).__name__}: {exc}",
            site=_SITE,
        )
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="an empty answer was accepted",
        witness="no exception",
        site=_SITE,
    )


CASE = Case(
    name="extraction-empty-answer-unbound-local",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an empty extraction answer is refused with ExtractionError",
    run=run,
    issue=461,
)

"""A manifest file that is empty, not a mapping, or not YAML must refuse the load as a
`ValueError` naming the file — the error every caller of `load_manifest` catches.

`load_manifest` (`contract/manifest.py`) runs for every manifest on every launch path, so
one scope's bad file stops them all and the message has to say where. The `ValueError` is
what the ingest allowlist gate and preflight's `forbidden_call` catch to report "no usable
manifest"; any other type escapes both. The case loads an empty file, a YAML list and a
file that does not parse.

Hermetic: the config root is a temporary directory.

**Control.** A well-formed manifest in the same root loads — otherwise a root the loader
could not read would raise for the wrong reason.

**Driven red.** Against the shipped defect (`b1693a7`) the case gave `empty: TypeError;
list: TypeError; unparsable: ParserError`. To repeat it, build the manifest with
`ExpertManifest(**yaml.safe_load(...))` and catch only pydantic's `ValidationError`.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/contract/manifest.py:772"
_FILES = {"empty": "", "list": "- scope: broken\n", "unparsable": "scope: [\n"}


def run() -> Finding | None:
    from thalamus.contract.manifest import load_manifest

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "experts").mkdir()
        (root / "experts" / "good.yaml").write_text("scope: good\nname: Good\n")
        try:
            load_manifest("good", base=root)
        except Exception as exc:  # noqa: BLE001
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="control failed: a well-formed manifest did not load",
                witness=f"{type(exc).__name__}: {exc}",
                site=_SITE,
            )
        wrong = []
        for label, text in _FILES.items():
            path = root / "experts" / f"{label}.yaml"
            path.write_text(text)
            try:
                load_manifest(label, base=root)
            except ValueError as exc:
                if str(path) not in str(exc):
                    wrong.append(f"{label}: ValueError without the path")
            except Exception as exc:  # noqa: BLE001
                wrong.append(f"{label}: {type(exc).__name__}")
            else:
                wrong.append(f"{label}: loaded")
    if not wrong:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="an unusable manifest file escapes load_manifest as an error its callers "
                "do not catch and that does not name the file",
        witness="; ".join(wrong),
        site=_SITE,
    )


CASE = Case(
    name="manifest-unusable-file-raises-named-value-error",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an empty, non-mapping or unparsable manifest refuses the load as a ValueError naming the file",
    run=run,
    issue=535,
    fixed=True,
)

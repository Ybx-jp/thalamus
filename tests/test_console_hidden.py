"""An element the console hides with `hidden` is hidden.

The UA's `[hidden] { display: none }` loses to any author rule that sets `display`, so
a class that declares one keeps its element on screen while the script believes it is
gone. The read view did this: switching back to the terminal drew the pane with the
whole transcript still laid out beneath it.

This reads declarations, the weaker claim: it says each such class has its own
`[hidden]` rule, not that nothing else outranks it. It is the check that names the
missing rule before anyone sees the result.
"""

from __future__ import annotations

import re
from pathlib import Path

STATIC = (Path(__file__).parent.parent / "packages" / "thalamus-console" / "src"
          / "thalamus_console" / "static")


def _hidden_classes() -> set[str]:
    """Every class on an element that `index.html` ships with `hidden`, or that the
    script hides through `.hidden =` by id."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    classes: set[str] = set()
    for tag in re.findall(r"<[a-z]+\b[^>]*>", html):
        if not re.search(r"\shidden(\s|>|/)", tag):
            continue
        m = re.search(r'class="([^"]*)"', tag)
        if m:
            classes.update(m.group(1).split())
    return classes


def _sets_display(css: str, cls: str) -> bool:
    """True if a rule whose selector is exactly `.cls` sets a `display` other than none."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        names = [s.strip() for s in selectors.split(",")]
        if f".{cls}" in names:
            m = re.search(r"display:\s*([a-z-]+)", body)
            if m and m.group(1) != "none":
                return True
    return False


def test_every_hidden_element_whose_class_sets_display_has_a_hidden_rule():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    missing = sorted(cls for cls in _hidden_classes()
                     if _sets_display(css, cls)
                     and not re.search(rf"\.{re.escape(cls)}\[hidden\]", css))
    assert not missing, f"`hidden` does not hide these, their class sets display: {missing}"


def test_the_check_sees_the_read_view():
    # The control: the case that went wrong is in the set this file checks.
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "read" in _hidden_classes() and _sets_display(css, "read")

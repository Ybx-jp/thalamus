"""The prompt suggestion the composer shows as its placeholder, read off the pane.

Claude Code draws its suggested next prompt greyed out (SGR 2) after the `❯` prompt
and writes it nowhere else, so `prompt_suggestion` reads it from a capture taken with
`-e`. The prompt rows below are the shape 2.1.332 drew, captured on this box
2026-11-29.
"""

from thalamus_console.server import prompt_suggestion

BORDER = "\x1b[2m\x1b[38;5;244m" + "─" * 60 + "\x1b[39m\x1b[22m"


def screen(*prompt_rows: str) -> str:
    return "\n".join(["⏺ Done.", "", BORDER, *prompt_rows, BORDER, "  ? for shortcuts"])


def test_a_dim_suggestion_is_read():
    s = screen("\x1b[39m❯ \x1b[2mupdate the mockup to match the build\x1b[0m")
    assert prompt_suggestion(s) == "update the mockup to match the build"


def test_an_empty_input_has_none():
    assert prompt_suggestion(screen("\x1b[39m❯ ")) == ""


def test_a_typed_draft_is_not_a_suggestion():
    assert prompt_suggestion(screen("\x1b[39m❯ fix the composer")) == ""
    # A draft at normal intensity beside dim text is still a draft.
    assert prompt_suggestion(screen("\x1b[39m❯ fix \x1b[2mthe composer\x1b[0m")) == ""


def test_a_long_suggestion_continues_on_the_dim_rows_below():
    s = screen("\x1b[39m❯ \x1b[2madd the global hidden rule and\x1b[0m",
               "  \x1b[2mrerun the browser case\x1b[0m")
    assert prompt_suggestion(s) == "add the global hidden rule and rerun the browser case"


def test_colour_parameters_are_not_read_as_dim():
    # 38;5;2 is a colour whose index is 2, not the dim attribute.
    s = screen("\x1b[39m❯ \x1b[38;5;2mgreen text\x1b[39m")
    assert prompt_suggestion(s) == ""


def test_no_prompt_on_screen_has_none():
    assert prompt_suggestion("$ ls\nfoo  bar\n") == ""

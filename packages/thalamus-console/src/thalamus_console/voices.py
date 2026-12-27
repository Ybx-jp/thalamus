"""What lands in the operator's slot of a transcript that he did not write.

Claude Code delivers several kinds of text as a user turn: a background task's notice,
a subagent's hand-back, another session's message, and the bookkeeping around a slash
or `!` command. The read view draws only what he wrote with his rule (designer, frame
11, "Not yours"); everything else is drawn as what it is. This module reads each kind
out of its harness wrapper and returns the words the row needs, so no tag, id or path
reaches the screen. Pure functions of text: `transcript.Feed` decides where each one
lands.

The wrappers were read off this box's transcripts (Claude Code 2.1.332, 2026-11-30):
a `<task-notification>` carries `<status>`, `<summary>`, and for a monitor `<event>`;
a peer's message carries its clean text on the record's `origin` (`body`, and for a
subagent's hand-back `handbackReportText` and `handbackToolUseId`), with the tagged
text in the content as the fallback a record without an origin still has.
"""

from __future__ import annotations

import html
import re

_NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
# Claude Code closes a paste with its id repeated, `</pasted_content id="b8d9">`
# (measured 2026-11-30); an unclosed one runs to the end of the prompt.
_PASTE = re.compile(r"<pasted_content\b[^>]*>\n?(.*?)\n?(?:</pasted_content\b[^>]*>|\Z)", re.S)
_OUTPUT_TAGS = ("bash-stdout", "bash-stderr", "local-command-stdout", "local-command-stderr")

# A task's status as the notice says it, and the tone it is drawn in. The word is the
# server's: the client prints it and colours it by the tone, deciding neither.
_STATUS = {
    "completed": ("finished", "ok"),
    "failed": ("failed", "danger"),
    "killed": ("stopped", "muted"),
    "stopped": ("stopped", "muted"),
    "cancelled": ("stopped", "muted"),
    "canceled": ("stopped", "muted"),
}
_EVENT = ("event", "muted")


def _field(body: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S)
    return m.group(1).strip() if m else ""


def _between(text: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}\b[^>]*>\n?(.*?)\n?</{tag}>", text, re.S)
    return m.group(1) if m else None


def notices(text: str) -> list[dict]:
    """Every `<task-notification>` in `text`, read (`notice`)."""
    return [notice(m.group(1)) for m in _NOTICE.finditer(text)]


def notice(body: str) -> dict:
    """One task notification, as the row draws it, or a subagent's to fold.

    A subagent's own notice ("Agent "…" finished") is returned as `{"agent": id,
    "ran": seconds}` and is never drawn alone: it folds into that agent's report card.
    Every other notice is `{"word", "tone", "text", "task_id", "exit", "output_file"}`.
    The text is the task's own description, the quoted part of its summary, with
    " — exit N" only when N is not 0. A monitor's notice that carries an event adds
    `{"event", "event_lines"}`, the event with its line breaks, drawn under the
    description (A0361, cites-as-live). A summary that does not parse is shown as it
    is, never dropped.
    """
    # The notice's fields are XML-escaped (`2&gt;&amp;1`, measured 2026-11-30); they
    # are read back to the text the task was given.
    summary = html.unescape(_field(body, "summary"))
    status = _field(body, "status")
    event = html.unescape(_field(body, "event"))
    task_id = _field(body, "task-id")
    ms = re.search(r"<duration_ms>(\d+)</duration_ms>", body)
    if re.fullmatch(r'Agent "(.*)" \S+', summary, re.S):
        return {"agent": task_id, "ran": int(ms.group(1)) / 1000 if ms else None}
    word, tone = _STATUS.get(status, (status, "muted") if status else _EVENT)
    exit_code = None
    if m := re.fullmatch(r'Background command "(.*)" completed \(exit code (\d+)\)',
                         summary, re.S):
        text, exit_code = m.group(1), int(m.group(2))
    elif m := re.fullmatch(r'Background command "(.*)" failed with exit code (\d+)',
                           summary, re.S):
        text, exit_code = m.group(1), int(m.group(2))
        word, tone = _STATUS["failed"]
    elif m := re.fullmatch(r'Monitor event: "(.*)"', summary, re.S):
        text = m.group(1)
        word, tone = _EVENT
    elif m := re.fullmatch(r'Monitor "(.*)" (stream ended)', summary, re.S):
        text = f"{m.group(1)}: {m.group(2)}"
        word, tone = _EVENT
    elif m := re.fullmatch(r'Background command "(.*)" \S.*', summary, re.S):
        text = m.group(1)
    else:
        text = summary or body.strip()
    if exit_code:
        text += f" — exit {exit_code}"
    drawn = {"word": word, "tone": tone, "text": text.strip(), "task_id": task_id,
             "exit": exit_code, "output_file": html.unescape(_field(body, "output-file"))}
    if event:
        drawn |= {"event": event, "event_lines": event.count("\n") + 1}
    return drawn


def handback_text(raw: str) -> str:
    """A subagent's report out of its tagged delivery: the frame, the closing note and
    the indent the harness adds to every line removed."""
    inner = _between(raw, "agent-message")
    inner = raw if inner is None else inner
    cut = inner.find("The report follows:\n")
    if cut >= 0:
        inner = inner[cut + len("The report follows:\n"):]
    return "\n".join(ln[2:] if ln.startswith("  ") else ln
                     for ln in inner.split("\n")).strip()


def message_body(raw: str) -> str:
    """Another session's message out of its tagged delivery, without the preamble and
    the reply instructions the harness wraps it in."""
    inner = _between(raw, "cross-session-message")
    return (raw if inner is None else inner).strip()


# A compaction's description when Claude Code writes no line of its own for it: the
# words its terminal shows for a compaction (unpinned harness fact, read from the CLI).
COMPACTED = "Conversation compacted"


def compaction(meta: dict) -> dict:
    """A compaction's notice (frame 11, item 6), from its `compact_boundary` record's
    `compactMetadata`: the word, the description, and the facts line it opens to,
    "automatic · 327k → 18k tokens", leaving out whatever is missing. The description
    is `Conversation compacted` until Claude Code's own line for the compaction
    arrives (`compaction_line`)."""
    trigger = meta.get("trigger") if isinstance(meta, dict) else None
    pre = meta.get("preTokens") if isinstance(meta, dict) else None
    post = meta.get("postTokens") if isinstance(meta, dict) else None
    facts = [{"auto": "automatic"}.get(trigger, trigger)] if isinstance(trigger, str) else []
    if isinstance(pre, int) and isinstance(post, int):
        facts.append(f"{_tokens(pre)} → {_tokens(post)} tokens")
    elif isinstance(pre, int):
        facts.append(f"{_tokens(pre)} tokens before")
    return {"word": "compacted", "tone": "muted", "text": COMPACTED,
            "facts": " · ".join(facts)}


def compaction_line(content: object) -> tuple[str, str] | None:
    """Claude Code's own line for a compaction, from the `informational` record it
    writes after one it ran on its own (unpinned harness fact): the line up to its ` · `
    separator, and what follows it, a settings tip, or "". None for any other line.
    Matched on its first word only, so a wording not seen yet still lands."""
    if not isinstance(content, str) or not content.startswith("Compacted"):
        return None
    parts = re.split(r"\s+·\s+", content, maxsplit=1)
    return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")


def refusal(status: str, reason: str) -> dict:
    """A call auto mode refused (`blocked`) or gave no verdict on (`not_run`), as its
    notice row says it (designer, frames 14, 14b): the word in its column, its tone, and
    the line under the call's phrase. Nothing of the harness's own text: the category is
    the one piece of it shown, spelled as Claude Code spells it. No advice and no
    settings link: the session's own next reply says what happens next."""
    if status == "blocked":
        why = "auto mode refused it" + (f" · {reason}" if reason else "")
        return {"word": "blocked", "tone": "warn", "why": why}
    return {"word": "not run", "tone": "muted",
            "why": "auto mode gave no verdict — not a refusal; the session can run it again"}


def reread(fresh: int) -> dict:
    """The notice under a turn whose call found the cache expired (frame 15d)."""
    return {"word": "re-read", "tone": "muted",
            "text": f"the cache had expired, so this turn read {_tokens(fresh)} tokens in fresh"}


def _tokens(n: int) -> str:
    return f"{round(n / 1000)}k" if n >= 1000 else str(n)


def compaction_summary(text: str) -> str:
    """The summary a compaction writes, without its frame, its system reminder and the
    instructions to the model that close it."""
    start = text.find("Summary:")
    body = text[start + len("Summary:"):] if start >= 0 else re.sub(
        r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S)
    end = body.find("If you need specific details from before compaction")
    return (body[:end] if end >= 0 else body).strip()


def message_sender(raw: str) -> str:
    m = re.search(r'<cross-session-message\b[^>]*\bfrom-name="([^"]*)"', raw)
    return m.group(1) if m else ""


def command(text: str) -> str | None:
    """A slash command (`/clear args`) or a `!` command (`! cmd`), or None."""
    lead = text.lstrip()
    if lead.startswith("<command-name>"):
        return f"{_field(lead, 'command-name')} {_field(lead, 'command-args')}".strip()
    if lead.startswith("<bash-input>"):
        return "! " + _field(lead, "bash-input")
    return None


def output(text: str) -> str | None:
    """What a slash or `!` command printed, or None when `text` is not its output."""
    lead = text.lstrip()
    if not lead.startswith(tuple(f"<{t}>" for t in _OUTPUT_TAGS)):
        return None
    parts = [_between(lead, t) for t in _OUTPUT_TAGS]
    return "\n".join(p.strip("\n") for p in parts if p and p.strip())


def pastes(text: str) -> tuple[str, list[dict] | None]:
    """The operator's own words, and his prompt in order as words and pastes.

    The list is None when the prompt holds no paste, so a plain prompt is drawn as it
    always was. A paste keeps its text whole; the row holds it to four lines.
    """
    if "<pasted_content" not in text:
        return text, None
    parts: list[dict] = []
    words: list[str] = []
    at = 0
    for m in _PASTE.finditer(text):
        before = text[at:m.start()].strip()
        if before:
            parts.append({"t": "words", "text": before})
            words.append(before)
        parts.append({"t": "paste", "text": m.group(1),
                      "lines": m.group(1).count("\n") + 1})
        at = m.end()
    rest = text[at:].strip()
    if rest:
        parts.append({"t": "words", "text": rest})
        words.append(rest)
    if not any(p["t"] == "paste" for p in parts):
        return text, None
    return "\n\n".join(words), parts

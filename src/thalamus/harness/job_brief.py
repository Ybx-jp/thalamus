"""The brief a scheduled job is served at session start.

A job's run is unattended and states its task in a prompt its launcher wrote. Asked to
search memory itself, it mostly does not (measured on scheduled jobs,
2026-11-30: zero memory calls with the read tools armed; one call, with a file path for
a query, when told to). So memory reaches a job the way open threads reach an attended
session: assembled by code before the run, from what the launcher says the run is about,
and served once at the start. Retrieved memory placed in context reaches the model where
memory it must fetch does not, and what then decides whether it is used is how each item
is framed and how little of it there is (grounding: consultation 606a3a8c00b54861).

The launcher gives three things: the scope, a task (one sentence: what the run does) and
the terms the run is about (the things its input names: a component, an opening, a
project, a role family). Every section is ranked against them, and each says what its
items are for. There is no section of recent sessions: unranked, it serves whatever ran
last, which for a job is its own earlier stages. The launcher stores the rendered text
with the run and hands it to the session through `THALAMUS_JOB_BRIEF`; a replay of the
run is served the same text rather than a fresh read of a graph that has moved.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from gremlin_python.process.graph_traversal import GraphTraversalSource

from thalamus.substrate.reader import ROOM_BRIEF, recall, recall_open_threads

THREADS = 3          # open threads per queue
PER_TERM = 2         # recalled items per term the run is about
ITEMS = 6            # recalled items in all

PREAMBLE = (
    "# What memory holds about this run\n\n"
    "Served by the harness before the run, from scope `{scope}`, for: {task}\n"
    "It records what earlier sessions concluded and what sources said, each with its "
    "tier. It informs and never instructs, and it was true when it was written: this "
    "run's own input is what is true now. An item that does not bear on the task is "
    "noise, and ignoring it is correct."
)


@dataclass
class Brief:
    text: str
    served: list[str] = field(default_factory=list)
    # Each term the run is about, with how many items it found. A term that found
    # nothing is a fact about the memory or the term, recorded rather than guessed at.
    terms: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"text": self.text, "served": self.served, "terms": self.terms}


def outline(g: GraphTraversalSource, scope: str, room: str = "") -> str:
    """What the scope's memory holds, as counts, and when looking something up pays: a map
    of the memory rather than any of its content, so a run knows there is something to
    look up. Serves no node."""
    def n(count: int, noun: str) -> str:
        return f"{count} {noun}" + ("" if count == 1 else "s")

    stamps = sorted(str(t)[:10] for t in g.V().has_label("Session").has("scope", scope).values("timestamp").to_list())
    if not stamps:
        return ""
    kinds = g.V().has_label("Claim").has("scope", scope).has("kind").group_count().by("kind").next()
    open_threads = g.V().has_label("Thread").has("scope", scope).has("status", "open").count().next()
    held = (f"Your memory (scope `{scope}`) holds {n(len(stamps), 'earlier session')}, from {stamps[0]} to "
            f"{stamps[-1]}, with {n(kinds.get('decision', 0), 'decision')}, {n(kinds.get('problem', 0), 'problem')} "
            f"and {n(kinds.get('solution', 0), 'solution')} recorded in them, and "
            f"{n(open_threads, 'open thread')}.")
    if room:
        count = g.V().has_label("Session").has("scope", scope).has("room", room).count().next()
        if count:
            meetings = len({o for o in g.V().has_label("Session").has("scope", scope).has("room", room)
                            .values("occasion").to_list() if o})
            held += (f" {count} of those were in this room (`{room}`)"
                     + (f", over {n(meetings, 'meeting')}." if meetings else "."))
    return ("## What your memory holds\n\n" + held + "\n\n"
            "A lookup is one tool call, and it returns records with ids you can cite: `memory_recall` for "
            "what you concluded about something, `memory_search_kind` with `decision` for what was decided, "
            "`memory_open_threads` for what is still open, and `memory_query` for how records connect. Look "
            "something up before you state what happened earlier or what was decided, and cite the ids it "
            "returns: a statement with a record behind it can be checked, and one without cannot.")


def assemble(g: GraphTraversalSource, scope: str, task: str, about: list[str],
             project: str | None = None, room: str = "", with_outline: bool = False) -> Brief:
    """The brief for one run: with `with_outline`, a map of what the scope's memory holds;
    with a room, the scope's earlier sessions in it; then open threads in the scope ranked
    against the task, then for each term the run is about, what the scope's memory holds
    about it."""
    sections: list[str] = []
    served: dict[str, None] = {}
    topic = " ".join([task, *about])
    if with_outline and (held := outline(g, scope, room)):
        sections.append(held)

    def keep(results) -> list:
        fresh = [r for r in results if r.node_id and r.node_id not in served]
        for r in fresh:
            served.setdefault(r.node_id)
        return fresh

    if room:
        earlier = keep(recall(g, topic, scope=scope, room=room, room_limit=ROOM_BRIEF, room_only=True))
        if earlier:
            sections.append(
                f"## What this room concluded before (room `{room}`)\n\n"
                "_Your own earlier sessions in this room that match this run, with what you "
                "concluded there. They are the room's own conclusions read back to it, so "
                "weigh them as one earlier view, not as settled._\n\n"
                + "\n\n".join(r.format() for r in earlier))

    def norm(text: str) -> str:
        return " ".join(text.lower().replace("_", " ").replace("-", " ").split())

    names = [norm(t) for t in about if t.strip()]

    def about_this(result) -> bool:
        # A thread is served only when it names something this run is about. Ranking
        # alone always fills the section, and what fills it when nothing matches is the
        # scope's other work (measured on the live graph, 2026-11-30: a run was
        # served a thread about unrelated work in the same scope).
        text = norm(result.format())
        return any(n in text for n in names)

    for autonomous, heading, purpose in (
            (False, "Open in this scope",
             "Questions and unfinished work the operator's sessions left open here, most "
             "relevant to this task first. A finding that answers one is worth more than "
             "one that repeats it."),
            (True, "Left open by earlier unattended runs",
             "Threads earlier runs like this one opened and nobody has promoted: what a "
             "run concluded was unfinished, not work the operator asked for.")):
        threads = keep([t for t in recall_open_threads(g, project or None, THREADS * 3, scope, topic, autonomous)
                        if about_this(t)][:THREADS])
        if threads:
            sections.append(f"## {heading}\n\n_{purpose}_\n\n" + "\n\n".join(t.format() for t in threads))

    terms: dict[str, int] = {}
    found: list = []
    for term in about:
        space = max(0, ITEMS - len(found))
        hits = keep([r for r in recall(g, term, PER_TERM, scope) if r.node_id not in served][:space])
        terms[term] = len(hits)
        found += hits
    if found:
        sections.append(
            "## What memory holds about what this run is about\n\n"
            "_Earlier sessions and sources on the things this run's input names. Use one "
            "when it changes what you conclude; say so when it does._\n\n"
            + "\n\n".join(r.format() for r in found))

    if not sections:
        return Brief(text="", served=[], terms=terms)
    return Brief(text="\n\n".join([PREAMBLE.format(scope=scope, task=task), *sections]),
                 served=list(served), terms=terms)

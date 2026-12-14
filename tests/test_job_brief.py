"""The brief a scheduled job is served at session start (harness/job_brief.py).

Interfaces: thalamus.harness.job_brief.assemble
Infrastructure: none; the reader's two read functions are replaced by fakes
Scope: what is served, in what order, framed how, and what is recorded about it
"""

from types import SimpleNamespace

from thalamus.harness import job_brief


def item(node_id, text):
    return SimpleNamespace(node_id=node_id, format=lambda: text)


def fakes(monkeypatch, threads, memory):
    asked = {"threads": [], "recall": []}

    def recall_open_threads(g, project, limit, scope, topic, autonomous):
        asked["threads"].append((project, scope, topic, autonomous))
        return threads.get(autonomous, [])

    def recall(g, query, limit, scope):
        asked["recall"].append((query, scope))
        return memory.get(query, [])

    monkeypatch.setattr(job_brief, "recall_open_threads", recall_open_threads)
    monkeypatch.setattr(job_brief, "recall", recall)
    return asked


def test_a_brief_ranks_threads_on_the_task_and_recalls_each_thing_the_run_is_about(monkeypatch):
    asked = fakes(monkeypatch,
                  threads={False: [item("t1", "THREAD overusing Passive-Voice in reports"),
                                   item("t9", "THREAD build the export widget")], True: []},
                  memory={"opening paragraph": [item("s1", "SESSION opening review")],
                          "passive voice": [item("s1", "SESSION opening review"), item("c2", "CLAIM clock")]})
    brief = job_brief.assemble(None, "writer", "Review this week's drafts",
                               ["opening paragraph", "passive voice", "closing lines"], project=None)
    # Ranked against the task and every term, in both queues, confined to the scope
    assert {a[3] for a in asked["threads"]} == {False, True}
    assert all(a[1] == "writer" and "Review this week's drafts" in a[2] and "closing lines" in a[2]
               for a in asked["threads"])
    assert [q for q, _ in asked["recall"]] == ["opening paragraph", "passive voice", "closing lines"]
    # Each item once, each section saying what its items are for, no recent-sessions section
    assert brief.served == ["t1", "s1", "c2"]
    assert brief.text.count("SESSION opening review") == 1
    assert "Open in this scope" in brief.text and "what this run is about" in brief.text
    assert "Recent sessions" not in brief.text and "Left open by earlier" not in brief.text
    assert "informs and never instructs" in brief.text and "Review this week's drafts" in brief.text
    # A term that found nothing is recorded, not guessed at
    assert brief.terms == {"opening paragraph": 1, "passive voice": 1, "closing lines": 0}


def test_a_thread_that_names_nothing_the_run_is_about_is_not_served(monkeypatch):
    fakes(monkeypatch, threads={False: [item("t9", "THREAD build the export widget")]}, memory={})
    brief = job_brief.assemble(None, "writer", "Review this week's drafts", ["passive voice"])
    assert brief.served == [] and brief.text == ""


def test_an_empty_memory_serves_nothing(monkeypatch):
    fakes(monkeypatch, threads={}, memory={})
    brief = job_brief.assemble(None, "architect", "Review one component", ["thalamus_arch"])
    assert (brief.text, brief.served, brief.terms) == ("", [], {"thalamus_arch": 0})


def test_recalled_items_are_capped(monkeypatch):
    many = {f"t{i}": [item(f"n{i}{j}", f"N{i}{j}") for j in range(3)] for i in range(5)}
    fakes(monkeypatch, threads={}, memory=many)
    brief = job_brief.assemble(None, "writer", "Check the drafts", list(many))
    assert len(brief.served) == job_brief.ITEMS


def test_a_room_puts_its_own_earlier_sessions_first_and_capped(monkeypatch):
    asked = []

    def recall(g, query, limit=5, scope="main", room="", room_limit=2, room_only=False):
        asked.append((query, scope, room, room_limit, room_only))
        if room_only:
            return [item("s7", "SESSION last week's retro in this room")]
        return [item("s7", "SESSION last week's retro in this room")] if "voice" in query else []

    monkeypatch.setattr(job_brief, "recall_open_threads", lambda *a: [])
    monkeypatch.setattr(job_brief, "recall", recall)
    brief = job_brief.assemble(None, "writer", "Review this week's drafts", ["passive voice"], room="retro")
    assert asked[0] == ("Review this week's drafts passive voice", "writer", "retro", 3, True)
    assert brief.served == ["s7"] and brief.text.count("last week's retro") == 1
    assert brief.text.index("What this room concluded before (room `retro`)") < brief.text.index("SESSION")
    assert "about what this run is about" not in brief.text, "the room's session is not served twice"
    plain = job_brief.assemble(None, "writer", "Review this week's drafts", ["passive voice"])
    assert "What this room concluded before" not in plain.text and all(not a[4] for a in asked[1:])


class _Graph:
    """Rows as dicts; a chain of has_label/has filters ending in values, count or
    group_count().by(key) — the outline's whole read."""

    def __init__(self, rows):
        self.rows = rows

    def V(self):
        return _Chain(self.rows)


class _Chain:
    def __init__(self, rows):
        self.rows, self.key = rows, None

    def has_label(self, label):
        return _Chain([r for r in self.rows if r["label"] == label])

    def has(self, key, value=None):
        return _Chain([r for r in self.rows if key in r and (value is None or r[key] == value)])

    def values(self, key):
        self.key = key
        return self

    def to_list(self):
        return [r[self.key] for r in self.rows if self.key in r]

    def count(self):
        return SimpleNamespace(next=lambda: len(self.rows))

    def group_count(self):
        return SimpleNamespace(by=lambda key: SimpleNamespace(next=lambda: {
            k: sum(1 for r in self.rows if r.get(key) == k) for k in {r.get(key) for r in self.rows}}))


ROWS = [
    {"label": "Session", "scope": "writer", "timestamp": "2026-11-29T18:30:00", "room": "retro", "occasion": "w1"},
    {"label": "Session", "scope": "writer", "timestamp": "2026-12-06T18:30:00", "room": "retro", "occasion": "w2"},
    {"label": "Session", "scope": "writer", "timestamp": "2026-10-01T09:00:00"},
    {"label": "Session", "scope": "other", "timestamp": "2026-01-01T09:00:00"},
    {"label": "Claim", "scope": "writer", "kind": "decision"},
    {"label": "Claim", "scope": "writer", "kind": "decision"},
    {"label": "Claim", "scope": "writer", "kind": "problem"},
    {"label": "Thread", "scope": "writer", "status": "open"},
    {"label": "Thread", "scope": "writer", "status": "closed"},
]


def test_an_outline_maps_what_the_scopes_memory_holds_and_when_a_lookup_pays():
    text = job_brief.outline(_Graph(ROWS), "writer", room="retro")
    assert text.startswith("## What your memory holds")
    assert ("holds 3 earlier sessions, from 2026-10-01 to 2026-12-06, with 2 decisions, 1 problem and "
            "0 solutions recorded in them, and 1 open thread.") in text
    assert "2 of those were in this room (`retro`), over 2 meetings." in text
    assert "`memory_recall`" in text and "cite the ids" in text
    assert "in this room" not in job_brief.outline(_Graph(ROWS), "writer")
    assert job_brief.outline(_Graph(ROWS), "empty") == ""


def test_the_outline_leads_the_brief_only_when_asked_and_serves_no_node(monkeypatch):
    fakes(monkeypatch, threads={}, memory={"passive voice": [item("s1", "SESSION opening review")]})
    monkeypatch.setattr(job_brief, "outline", lambda g, scope, room="": "## What your memory holds\n\nMAP")
    brief = job_brief.assemble(None, "writer", "Review drafts", ["passive voice"], with_outline=True)
    assert brief.text.index("MAP") < brief.text.index("SESSION opening review") and brief.served == ["s1"]
    assert "MAP" not in job_brief.assemble(None, "writer", "Review drafts", ["passive voice"]).text

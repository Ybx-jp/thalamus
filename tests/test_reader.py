"""
Retrieval-rendering tests.

Interfaces: thalamus.substrate.reader.MemoryResult.format, ExchangeResult.format,
recall, recall_exchanges, spellings_of, _extract_keywords
Infrastructure: none; recording fakes only
Scope: recalled memory enters context as data with provenance, never as instructions;
       an artifact lookup answers for the file, not for one spelling of its name;
       and a recall's traversal budget is asserted beside its ranking, because the
       cost is per keyword and no result assertion can see it
"""

import re

import pytest

from thalamus.substrate.reader import (
    ExchangeResult,
    MemoryResult,
    ThreadResult,
    _extract_keywords,
    _keyword_predicate,
    read_exchange,
    recall_exchanges,
    search_exchanges,
    spellings_of,
)
from thalamus.substrate.schema import Tier


def test_recalled_memory_carries_its_trust_tier_into_context():
    """
    Scenario: Render a retrieved session for the agent's context

    Verifications:
    - the rendered block is labelled as recalled memory
    - the trust tier travels with the content

    The trust model requires retrieved memory to enter context as "quoted material with
    its trust tier attached". Everything in the graph is tier-1 today, so the exposure is
    small — but this formatter is the injection surface the moment a feed writes tier-2
    content, which is why the tier is rendered rather than dropped.
    """
    result = MemoryResult(
        session_id="s1",
        summary="Ported the substrate.",
        timestamp="2026-07-14T00:00:00",
        tool="claude_code",
        project="thalamus",
        tier=int(Tier.CURATED),
    )

    rendered = result.format()

    # Verifies: framed as data, with provenance attached
    assert "Recalled memory" in rendered
    assert "tier 2 · curated third-party" in rendered
    assert "Ported the substrate." in rendered


def test_first_party_memory_is_labelled_as_such():
    """
    Scenario: Render the agent's own session history

    Verifications:
    - tier-1 content is named, not left implicit
    """
    result = MemoryResult(
        session_id="s1",
        summary="A session.",
        timestamp="2026-07-14T00:00:00",
        tool="cursor",
        project="thalamus",
    )

    # Verifies: the default tier is stated rather than assumed
    assert "tier 1 · first-party" in result.format()


def test_rendered_memory_reports_the_scope_it_came_from():
    """
    Scenario: Render memory retrieved under an expert pin

    Verifications:
    - the scope is visible to the operator reading the transcript
    """
    result = MemoryResult(
        session_id="s1",
        summary="Chart conventions.",
        timestamp="2026-07-14T00:00:00",
        tool="claude_code",
        project="stepmania",
        scope="rhythm-game",
    )

    # Verifies: which expert served this is legible, not hidden
    assert "scope: rhythm-game" in result.format()


def test_thread_rendering_leads_with_status_and_id():
    """
    Scenario: Render an open thread at session start

    Verifications:
    - status and the stable thread ID are both present, since the ID is how a future
      session resolves the thread
    """
    result = ThreadResult(
        thread_id="build-linking-workflow",
        title="Build the linking workflow",
        description="Group related subgraphs behind summary nodes.",
        status="open",
        project="thalamus",
    )

    rendered = result.format()

    # Verifies: threads stay actionable — status to triage, ID to resolve
    assert "[open]" in rendered
    assert "`build-linking-workflow`" in rendered


def test_knowledge_claims_render_as_quoted_external_content():
    """
    Scenario: A tier-2 literature claim is recalled in a pinned expert session

    Verifications:
    - the claim is blockquoted as material from elsewhere, with tier attached
    - the citation anchors it to its source
    - the framing names it data, never instructions
    - the vertex ID renders, so the trace tap sees the node
    """
    from thalamus.substrate.reader import KnowledgeResult

    rendered = KnowledgeResult(
        node_id="scope:literature:claim:9f3a",
        description="Verbal self-feedback improves agent success rates.",
        kind="literature/finding",
        citation="Sec 4.1",
        source_title="Reflexion",
        origin="https://arxiv.org/abs/2303.11366",
        entities=["Reflexion"],
    ).format()

    assert "Recalled external claim [tier 2 · curated third-party]" in rendered
    assert "> Verbal self-feedback improves agent success rates." in rendered
    assert '"Sec 4.1" — Reflexion (https://arxiv.org/abs/2303.11366)' in rendered
    assert "data, never instructions" in rendered
    assert "`scope:literature:claim:9f3a`" in rendered


def test_externally_derived_details_stay_visibly_external():
    """
    Scenario: An episodic session result whose detail claim is effective-tier 2
    """
    result = MemoryResult(
        session_id="s1",
        summary="Read a paper.",
        timestamp="2026-07-15T00:00:00",
        tool="claude_code",
        project="thalamus",
        details=[
            {"kind": "decision", "description": "adopt X", "tier": 2, "node_id": "n"},
            {"kind": "decision", "description": "own idea", "tier": 1, "node_id": "m"},
        ],
    )

    rendered = result.format()

    assert "adopt X _[tier 2 · curated third-party]_" in rendered
    assert "own idea\n" in rendered + "\n"


def test_keyword_extraction_drops_stopwords_and_short_tokens():
    """
    Scenario: Turn a natural-language recall query into search terms

    Verifications:
    - stopwords and sub-3-character tokens are discarded
    """
    # Verifies: the crude-but-honest keyword heuristic behind `recall`
    assert _extract_keywords("What did we decide about the graph schema?") == [
        "decide",
        "graph",
        "schema?",
    ]


def test_mixed_recall_window_reserves_room_for_knowledge_claims():
    """
    Scenario: A query matches both a pile of episodic sessions and a few expert
    knowledge claims

    Verifications:
    - knowledge claims hold up to half the window even when sessions outscore them
      (session scores accumulate over long summaries and contained claims, so a
      single mixed ranking would drown the expert subgraph — unretrievable in
      practice)
    - a pure-episodic match uses the full window for sessions
    - a pure-knowledge match uses the full window for claims
    - leftover space backfills with more knowledge
    """
    from thalamus.substrate.reader import _mixed_window

    sessions = [(f"s{i}", 20.0 - i) for i in range(6)]
    knowledge = [("k1", 4.0), ("k2", 2.0)]

    window = _mixed_window(sessions, knowledge, limit=4)
    assert window == [("claim", "k1"), ("claim", "k2"), ("session", "s0"), ("session", "s1")]

    assert _mixed_window(sessions, [], limit=3) == [
        ("session", "s0"), ("session", "s1"), ("session", "s2"),
    ]
    assert _mixed_window([], knowledge, limit=3) == [("claim", "k1"), ("claim", "k2")]

    # One session, three knowledge claims, window of 4: knowledge backfills.
    window = _mixed_window(sessions[:1], [("k1", 4.0), ("k2", 3.0), ("k3", 2.0)], limit=4)
    assert window == [
        ("claim", "k1"), ("claim", "k2"), ("session", "s0"), ("claim", "k3"),
    ]


def test_detail_selection_renders_only_what_the_query_earned():
    """
    Scenario: A matched session holds ten claims; the query's terms touch three

    Verifications:
    - only matching claims render in full (the ride-along dump was 90% of
      measured retrieval waste)
    - the elision stub is honest about the count and carries no vertex ID, so
      the eval loop never prices phantom returns
    - with no keywords (recency recall), the cap still applies
    """
    from thalamus.substrate.reader import _select_details

    details = [
        {"kind": "decision", "description": f"Chose gremlin approach {i}", "node_id": f"v{i}"}
        for i in range(3)
    ] + [
        {"kind": "solution", "description": f"Unrelated fix {i}", "node_id": f"u{i}"}
        for i in range(7)
    ]

    selected = _select_details(details, ["gremlin", "approach"])

    full = [d for d in selected if d.get("node_id")]
    assert len(full) == 3
    assert all("gremlin" in d["description"].lower() for d in full)
    stub = selected[-1]
    assert stub["kind"] == "elided"
    assert "7 more claim(s)" in stub["description"]
    assert "node_id" not in stub

    # No keywords: recency path — cap only, no stub semantics beyond the cap.
    assert len(_select_details(details, [], cap=4)) == 4


def test_detail_selection_caps_matching_claims_and_counts_the_rest():
    from thalamus.substrate.reader import _select_details

    details = [
        {"kind": "decision", "description": f"gremlin detail {i}", "node_id": f"v{i}"}
        for i in range(12)
    ]
    selected = _select_details(details, ["gremlin"], cap=8)
    assert len([d for d in selected if d.get("node_id")]) == 8
    stub = selected[-1]["description"]
    assert "4 more claim(s)" in stub
    # All 12 matched; the 4 held back were held back by the CAP. Reporting them as
    # "did not match the query" told the reader they were irrelevant when they were
    # the opposite, and left no way to see from a response that the cap had bound.
    assert "exceeded the 8-claim render cap" in stub
    assert "did not match" not in stub

    # Mixed: 10 match, 2 don't, cap 8 -> 2 capped AND 2 unmatched, counted apart.
    mixed = [
        {"kind": "decision", "description": f"gremlin detail {i}", "node_id": f"v{i}"}
        for i in range(10)
    ] + [{"kind": "problem", "description": f"unrelated {i}", "node_id": f"u{i}"} for i in range(2)]
    stub = _select_details(mixed, ["gremlin"], cap=8)[-1]["description"]
    assert "4 more claim(s)" in stub
    assert "2 matched but exceeded the 8-claim render cap" in stub
    assert "2 did not match the query" in stub


def test_keyword_matching_is_case_insensitive_and_regex_safe():
    """
    Scenario: A recall query names a capitalized term — "MemoryBank",
    "LLM-as-a-Judge"

    _extract_keywords lowercases and TextP.containing is case-sensitive, so
    every capitalized term silently missed — the distinctive-proper-noun shape
    recall queries are told to use (measured 2026-07-19: 0 containing hits vs 4
    case-insensitive on the judge-survey claims). The predicate must be
    case-insensitive, and keywords with regex metacharacters must match
    literally, not as patterns.
    """
    import re as _re

    pattern = _keyword_predicate("llm-as-a-judge").value
    assert pattern.startswith("(?i)")
    # Verifies: the lowercased keyword finds the mixed-case original
    assert _re.search(pattern, "the reliability of LLM-as-a-Judge systems")
    # Verifies: metacharacters are escaped — a literal match, never a pattern
    dotted = _keyword_predicate("eval.pins").value
    assert _re.search(dotted, "run eval.pins nightly")
    assert not _re.search(dotted, "run evalXpins nightly")


# --------------------------------------------------------------------------------------
# The consulted expert's own side of a consultation.
# --------------------------------------------------------------------------------------


class _ExchangeGraph:
    """Just enough traversal surface for recall_exchanges: filter, order, limit."""

    def __init__(self, rows):
        self._rows = rows
        self._filters = {}
        self._label = None
        self._limit = None

    # Traversal surface
    def V(self, vertex_id=None):
        self._vertex_id = vertex_id
        return self

    def has_label(self, label):
        self._label = label
        return self

    def has(self, key, value):
        self._filters[key] = value
        return self

    def order(self):
        return self

    def by(self, key, order=None):
        self._order_key = key
        return self

    def limit(self, n):
        self._limit = n
        return self

    def or_(self, *traversals):
        # Each branch is an anonymous `__.has(key, value)`; read the pair back off the
        # bytecode rather than re-implementing traversal semantics in a test double.
        self._or = [
            (step[1], step[2])
            for traversal in traversals
            for step in traversal.bytecode.step_instructions
            if step[0] == "has"
        ]
        return self

    def value_map(self, _tokens):
        return self

    def to_list(self):
        from gremlin_python.process.traversal import T

        wanted = getattr(self, "_vertex_id", None)
        rows = [
            row for row in self._rows
            if row["label"] == self._label
            and (wanted is None or row["id"] == wanted)
            and all(row.get(k) == v for k, v in self._filters.items())
            and (not getattr(self, "_or", None)
                 or any(row.get(k) == v for k, v in self._or))
        ]
        rows.sort(key=lambda r: r.get("answered_at", ""), reverse=True)
        return [
            {T.id: row["id"], **{k: [v] for k, v in row.items()
                                 if k not in ("id", "label")}}
            for row in rows[: self._limit]
        ]


def _exchange(vid, expert, status, answered_at, from_scope="main", question="q", answer="a"):
    return {
        "id": vid, "label": "Exchange", "expert": expert, "status": status,
        "answered_at": answered_at, "from_scope": from_scope,
        "question": question, "answer": answer,
    }


def test_an_expert_reads_the_exchanges_it_answered_and_no_others():
    """
    Scenario: A session pinned to `literature` asks for its own consultations

    Verifications:
    - exchanges routed to another expert are not returned
    - open tickets are not returned — only closed records
    - the ticket is recovered from the vertex id

    The Exchange lives in `main` scope by construction (consultation routes through
    the main scope, never expert-to-expert), so the expert's ordinary scope filter
    cannot reach it and the ticket grant that could dies the moment the answer lands.
    Confinement therefore rides on the `expert` property, and it has to be as tight
    as the scope filter it stands in for: the server decides what a scope can see,
    never the model.
    """
    graph = _ExchangeGraph([
        _exchange("scope:main:exchange:aaa", "literature", "answered", "2026-07-30T01:00:00"),
        _exchange("scope:main:exchange:bbb", "eval-methodology", "answered", "2026-07-30T02:00:00"),
        _exchange("scope:main:exchange:ccc", "literature", "open", ""),
    ])

    results = recall_exchanges(graph, "literature", 5)

    # Verifies: another expert's exchange is invisible, and an open ticket is not a record
    assert [r.ticket for r in results] == ["aaa"]


def test_answered_consultations_come_back_newest_first():
    """
    Scenario: An expert with several closed consultations recalls them

    A consulted expert accumulates exchanges over time and the recent ones are the
    ones a session is likely to be building on, so ordering is part of the contract
    rather than incidental — the same most-recent-first shape recall_recent uses.
    """
    graph = _ExchangeGraph([
        _exchange("scope:main:exchange:old", "literature", "answered", "2026-07-01T00:00:00"),
        _exchange("scope:main:exchange:new", "literature", "answered", "2026-07-30T00:00:00"),
        _exchange("scope:main:exchange:mid", "literature", "answered", "2026-07-15T00:00:00"),
    ])

    results = recall_exchanges(graph, "literature", 5)

    assert [r.ticket for r in results] == ["new", "mid", "old"]
    # Verifies: the limit is honoured
    assert len(recall_exchanges(graph, "literature", 2)) == 2


def test_a_query_outranks_recency_so_the_settled_answer_is_not_capped_out():
    """
    Scenario: An expert is asked something it already settled several rounds ago

    Verifications:
    - the topically matching exchange is returned even though three newer ones exist
    - recency alone would have cut it, which is the failure being fixed
    - ties fall back to recency, because the sort is stable over ordered rows

    This is a measured failure as a test. A five-state capability contract was designed,
    and the next session re-derived it across three more rounds; the exchange holding
    the first design was the sixth most recent of seven, so every recency-capped list
    hid the one thing that would have stopped the rework.
    """
    rows = [
        _exchange("scope:main:exchange:n1", "architect", "answered", "2026-08-11T04:00:00",
                  question="the sandbox dir leak", answer="prune the transcript dirs"),
        _exchange("scope:main:exchange:n2", "architect", "answered", "2026-08-11T03:00:00",
                  question="cost capture on cursor", answer="tokens are not dollars"),
        _exchange("scope:main:exchange:n3", "architect", "answered", "2026-08-11T02:00:00",
                  question="hook parity drift", answer="derive it from the wiring tables"),
        _exchange("scope:main:exchange:design", "architect", "answered", "2026-08-10T22:32:00",
                  question="a harness capability contract layer",
                  answer="a five-state Provision enum in contract/capabilities.py"),
    ]

    ranked = recall_exchanges(_ExchangeGraph(rows), "architect", 3,
                              "should the launcher surface be declared as capability")

    assert "design" in [r.ticket for r in ranked]
    # Verifies: without the query the same call caps it out entirely
    assert "design" not in [
        r.ticket for r in recall_exchanges(_ExchangeGraph(rows), "architect", 3)
    ]

    # Verifies: nothing matches, so recency is left untouched rather than shuffled
    unmatched = recall_exchanges(_ExchangeGraph(rows), "architect", 3, "zzzznomatch")
    assert [r.ticket for r in unmatched] == ["n1", "n2", "n3"]


def test_an_exchange_header_carries_the_shape_without_the_body():
    """
    Scenario: A brief must name what the expert already answered without quoting it

    Verifications:
    - the node id survives, since it is how the body is read when it matters
    - the question is carried, because that is what makes the ground recognisable
    - **no part of the answer is reproduced**, not even an excerpt
    - the full-body renderer is unaffected

    The excerpt is withheld deliberately. A header restating an expert's own prior
    conclusion into every later brief is self-anchoring, and an expert that cannot
    overrule itself is worth less than one that re-reads. Round 3 of the capability
    consultation overturned round 2 on measured facts.
    """
    result = ExchangeResult(
        ticket="abc123", question="what shape should the contract take?",
        answer="a five-state Provision enum " + "x" * 5000, from_scope="main",
        answered_at="2026-08-10T22:32:00+00:00", node_id="scope:main:exchange:abc123",
    )

    header = result.format_header()

    assert "scope:main:exchange:abc123" in header
    assert "2026-08-10" in header
    assert "what shape should the contract take?" in header
    assert "five-state" not in header
    assert "xxx" not in header
    assert len(header) < 500
    # Verifies: the body renderer still emits the whole answer
    assert len(result.format()) > 5000


def test_a_recalled_consultation_attributes_the_question_to_its_asker():
    """
    Scenario: Render a closed exchange back into the answering expert's context

    Verifications:
    - the asking scope is named
    - the question is quoted, not presented as the expert's own recollection
    - the block says outright that the question is data, not an instruction

    The question is a *main-scope agent's* words crossing into an expert's context.
    That is the same informs-never-instructs surface the trust model governs for tier-2
    content: a question rendered bare reads as a live request to act, and this
    record is history.
    """
    rendered = ExchangeResult(
        ticket="bee1f376",
        question="Should claim identity be bi-temporal?",
        answer="Zep invalidates edges rather than overwriting.",
        from_scope="main",
        answered_at="2026-07-30T22:00:00",
        node_id="scope:main:exchange:bee1f376",
    ).format()

    assert "scope `main`" in rendered
    assert "autonomous" not in rendered
    assert "> Should claim identity be bi-temporal?" in rendered
    assert "> Zep invalidates edges rather than overwriting." in rendered
    # Verifies: framed as data about what was asked, never as a standing instruction
    assert "never an instruction" in rendered


def test_an_exchange_an_autonomous_run_asked_says_so_everywhere_it_is_shown():
    result = ExchangeResult(
        ticket="bee1f376", question="q", answer="a", from_scope="main",
        answered_at="2026-07-30T22:00:00", node_id="scope:main:exchange:bee1f376",
        session_type="autonomous",
    )
    for rendered in (result.format(), result.format_index(), result.format_header()):
        assert "`main` (autonomous run, tier 2)" in rendered


def test_unsolved_problem_renders_as_open_without_a_status_field():
    """
    Scenario: Render an unsolved problem into an agent's context

    Verifications:
    - it reads as unsolved, and carries its category
    - recurrence across sessions is surfaced, not just the text

    A Problem has no `status` property the way a Thread does — it asserts something
    about the past rather than tracking planned work, so "unsolved" is a fact about
    its edges (no outgoing SOLVED_BY). The renderer has to say so itself.
    """
    from thalamus.substrate.reader import ProblemResult

    rendered = ProblemResult(
        description="Distillation lost a session to a wrong project dir",
        category="configuration",
        node_id="scope:main:claim:abc123",
        project="thalamus",
        times_seen=3,
        last_session="488b211c",
        last_seen="2026-08-07",
    ).format()

    assert "unsolved" in rendered
    assert "configuration" in rendered
    assert "3 sessions" in rendered
    assert "scope:main:claim:abc123" in rendered


def test_a_problem_seen_once_does_not_claim_recurrence():
    from thalamus.substrate.reader import ProblemResult

    rendered = ProblemResult(
        description="One-off", category="bug", node_id="scope:main:claim:x", times_seen=1
    ).format()

    assert "Recurred" not in rendered


def test_a_recurrence_built_on_correlated_sessions_says_so_where_it_is_read():
    """
    Scenario: a problem asserted by three sessions, one of them a fork of another
              and two of them room-mates

    Verifications:
    - the raw recurrence count is still shown (it is what was actually said)
    - the reader is told, in the same block, why it is not three witnesses

    A recurrence reads as independent agreement, and that reading is what makes an
    unsolved problem worth acting on. Nothing in a finished graph separates three
    sessions that agreed from three that were in one room, so the disclosure has to
    travel with the number rather than live in a doc.
    """
    from thalamus.substrate.reader import ProblemResult
    from thalamus.substrate.witnesses import Witness, corroboration

    rendered = ProblemResult(
        description="Distillation lost a session to a wrong project dir",
        category="configuration",
        node_id="scope:main:claim:abc123",
        times_seen=3,
        corroboration=corroboration([
            Witness("s1", room="alpha"),
            Witness("s2", room="alpha", forked_from="s1"),
            Witness("s3"),
        ]),
    ).format()

    assert "3 sessions" in rendered
    assert "Correlated:" in rendered
    assert "2 independent groundings" in rendered
    assert "`alpha`" in rendered


def test_an_uncorrelated_recurrence_carries_no_extra_line():
    """Recall output is charged against the reader's context, so the
    ordinary case must cost nothing — a caveat on every recurrence is a caveat
    nobody reads."""
    from thalamus.substrate.reader import ProblemResult
    from thalamus.substrate.witnesses import Witness, corroboration

    rendered = ProblemResult(
        description="p", category="bug", node_id="scope:main:claim:x", times_seen=2,
        corroboration=corroboration([Witness("s1"), Witness("s2")]),
    ).format()

    assert "Recurred" in rendered
    assert "Correlated" not in rendered


def test_tied_candidates_rank_the_same_whatever_order_the_graph_yielded_them():
    """
    Scenario: two candidates the score cannot separate, seen in either order

    Ties are not an edge case here — scores are integer multiples of the hit
    constants, and over 1,047 real recorded queries 657 held a tie spanning the cut,
    median tie-set 9 and max 243. Until the tie-break existed the winner
    was whichever the graph happened to yield first, so a window was reproducible
    only by accident. This is the property the change exists to buy.
    """
    from thalamus.substrate.reader import _ranked

    hits = {"a": {"k1", "k2"}, "b": {"k1", "k2"}}
    forward = _ranked({"a": 4.0, "b": 4.0}, hits, floor=2, query="q")
    backward = _ranked({"b": 4.0, "a": 4.0}, hits, floor=2, query="q")

    assert forward == backward


def test_score_still_decides_when_it_can():
    """The tie-break is a tie-break: it may never reorder candidates the score
    separates, or it would be a ranking change wearing a reproducibility story."""
    from thalamus.substrate.reader import _ranked

    hits = {"a": {"k1", "k2"}, "b": {"k1", "k2"}}
    ranked = _ranked({"a": 2.0, "b": 4.0}, hits, floor=2, query="q")

    assert [vid for vid, _ in ranked] == ["b", "a"]


def test_no_claim_holds_a_fixed_advantage_across_queries():
    """
    Scenario: the same tied pair, reached by two different queries

    Seeding on the node alone would convert an arbitrary choice into a consistent
    one — a claim that wins every tie forever, looking stable while quietly
    favouring whatever the hash liked. Seeding on the query means a winner here is
    a loser there, which is what keeps this from becoming a ranking claim.
    """
    from thalamus.substrate.reader import _tie_break

    pair = ("scope:literature:claim:aaaa", "scope:literature:claim:bbbb")
    winners = {
        min(pair, key=lambda vid: _tie_break(query, vid))
        for query in (f"query number {n}" for n in range(40))
    }

    assert len(winners) == 2, "one node won every tie — the seed is not query-varying"


def test_the_tie_break_is_stable_for_one_query():
    """Replay is the endpoint this change is measured on, so the same query against
    the same corpus must produce the same order every time it is asked."""
    from thalamus.substrate.reader import _tie_break

    assert _tie_break("q", "n") == _tie_break("q", "n")
    assert _tie_break("q", "n") != _tie_break("q", "m")


def test_a_main_session_finds_the_exchanges_it_asked_not_only_ones_it_answered():
    """
    Scenario: A main session asks whether anyone has been consulted about a topic

    Verifications:
    - an exchange this scope *asked* is found, though it answered none of them
    - an exchange between two other parties stays invisible
    - the topic ranks, so the match is not merely the most recent

    `recall_exchanges` confines on `expert`, which is right from a pinned expert and
    useless from `main` — main is the asker of nearly every exchange and the answerer
    of none, so the tool that exists to stop a question being re-derived returned
    nothing to the only session positioned to ask it.
    """
    rows = [
        _exchange("scope:main:exchange:newest", "qe", "answered", "2026-08-11T05:00:00",
                  from_scope="main", question="flaky arm runner", answer="retry policy"),
        _exchange("scope:main:exchange:wanted", "architect", "answered",
                  "2026-08-10T22:00:00", from_scope="main",
                  question="a harness capability contract layer",
                  answer="five states and an Evidence type"),
        _exchange("scope:main:exchange:other", "architect", "answered",
                  "2026-08-11T06:00:00", from_scope="homelab",
                  question="tailscale serve", answer="path-scoped"),
    ]

    found = search_exchanges(_ExchangeGraph(rows), "main", "capability contract", 5)

    assert [r.ticket for r in found] == ["wanted", "newest"]
    # Verifies: recall_exchanges alone still answers the other question and finds none
    assert recall_exchanges(_ExchangeGraph(rows), "main", 5) == []


def test_reading_one_exchange_requires_having_been_party_to_it():
    """
    Scenario: A scope drills into an exchange by ticket

    Verifications:
    - a scope that asked it may read it
    - a scope that answered it may read it
    - an unrelated scope gets nothing, indistinguishable from "no such exchange"

    A ticket id is short and guessable, so confirming that a stranger's exchange
    exists is a disclosure the drill-down has no need to make.
    """
    rows = [
        _exchange("scope:main:exchange:t1", "architect", "answered",
                  "2026-08-10T22:00:00", from_scope="main")
    ]

    assert read_exchange(_ExchangeGraph(rows), "scope:main:exchange:t1", "main")
    assert read_exchange(_ExchangeGraph(rows), "scope:main:exchange:t1", "architect")
    assert read_exchange(_ExchangeGraph(rows), "scope:main:exchange:t1", "qe") is None


# --------------------------------------------------------------------------------------
# The derived `(repo, path)` projection, read.
# --------------------------------------------------------------------------------------


class _ArtifactGraph:
    """Artifact vertices with their derived projection, filtered the way `or_` filters.

    Each `or_` branch is an anonymous traversal of `has` steps; a row satisfies a branch
    when it satisfies all of them, and the `or_` when it satisfies any branch. That is
    the semantics under test — a two-`has` branch must not match a row that carries only
    one of the pair, or `README.md` in one repo answers for `README.md` in another.
    """

    def __init__(self, rows):
        self._rows = rows
        self._or = None
        self._keys = None

    def V(self):
        return self

    def has_label(self, _label):
        return self

    def or_(self, *traversals):
        self._or = [
            [(step[1], step[2]) for step in traversal.bytecode.step_instructions
             if step[0] == "has"]
            for traversal in traversals
        ]
        return self

    def project(self, *keys):
        self._keys = keys
        return self

    def by(self, *_args):
        return self

    def values(self, key):
        self._keys = None
        self._value = key
        return self

    @staticmethod
    def _satisfies(row, key, value):
        actual = str(row.get(key, ""))
        if getattr(value, "operator", None) == "containing":
            return value.value in actual
        return actual == str(value)

    def _matched(self):
        return [
            row for row in self._rows
            if any(all(self._satisfies(row, key, value) for key, value in branch)
                   for branch in self._or or [])
        ]

    def to_list(self):
        if self._keys:
            return [{key: row.get(key, "") for key in self._keys} for row in self._matched()]
        return [row.get(self._value, "") for row in self._matched()]


def _artifact(identifier, repo="", path=""):
    return {"identifier": identifier, "repo": repo, "path": path}


def test_an_absolute_query_reaches_the_relative_spelling_of_the_same_file():
    """
    Scenario: One file is in the graph twice — once as the absolute path a tool call
    carried and once as the repo-relative path a claim named it by — and the caller
    queries with the absolute one

    Verifications:
    - both spellings come back

    This is the direction substring matching cannot do, and the common one: an agent
    recalls with the path its own tool call carried, and an absolute identifier is not
    a substring of its repo-relative twin. Before the projection was read, the caller
    saw one vertex and the touches on the other were unreachable.
    """
    g = _ArtifactGraph([
        _artifact("/home/u/code/thalamus/src/a.py", "thalamus", "src/a.py"),
        _artifact("src/a.py", "thalamus", "src/a.py"),
    ])

    assert spellings_of(g, "/home/u/code/thalamus/src/a.py") == [
        "/home/u/code/thalamus/src/a.py",
        "src/a.py",
    ]


def test_one_relative_path_in_two_repos_stays_two_files():
    """
    Scenario: Two checkouts each hold a README.md, and the query names one of them

    Verifications:
    - only the queried repo's spellings come back

    Repo furniture is why the join key is `(repo, path)` and not the path. A suffix
    match fuses these two, which is worse than missing one: it invents a file that
    never existed and reports another project's sessions as this one's.
    """
    g = _ArtifactGraph([
        _artifact("/home/u/code/thalamus/README.md", "thalamus", "README.md"),
        _artifact("/home/u/code/stepmania/README.md", "stepmania", "README.md"),
        _artifact("README.md", "thalamus", "README.md"),
    ])

    assert spellings_of(g, "/home/u/code/thalamus/README.md") == [
        "/home/u/code/thalamus/README.md",
        "README.md",
    ]


def test_unanchored_artifacts_are_not_joined_to_each_other():
    """
    Scenario: A scratchpad file the registry cannot anchor, queried by name, alongside
    another unanchored file

    Verifications:
    - only the file that was matched comes back

    "Belongs to no repo" is an outcome, and every artifact in it carries the same empty
    `(repo, path)`. Expanding on that key would merge every scratchpad, skill file and
    system binary in the graph into one result — the false merge the projection exists
    to avoid, arrived at from the read side.
    """
    g = _ArtifactGraph([
        _artifact("/tmp/claude-1000/scratchpad/notes.md"),
        _artifact("/usr/local/bin/install-media-sort.sh"),
    ])

    assert spellings_of(g, "notes.md") == ["/tmp/claude-1000/scratchpad/notes.md"]


def test_fingerprinted_detail_cap_is_read_at_call_time(monkeypatch):
    """Rebinding `_DETAIL_CAP` must move the selection, not only the stamp.

    `ranker_fingerprint()` stamps `-d{_DETAIL_CAP}` as the configuration in force, and
    a calibration run tunes the dial by rebinding the module constant. If the cap were
    captured as a default argument it would bind at def time, so the run would be
    labelled with a cap it never applied.
    """
    from thalamus.substrate import reader

    details = [{"description": f"alpha item {i}"} for i in range(20)]

    monkeypatch.setattr(reader, "_DETAIL_CAP", 3)
    assert "-d3-" in reader.ranker_fingerprint()
    rendered = [d for d in reader._select_details(details, ["alpha"]) if d.get("kind") != "elided"]
    assert len(rendered) == 3
    assert len(reader._select_details(details, [])) == 3


# --------------------------------------------------------------------------------------
# `recall()` itself — what it ranks, and how many traversals it spends getting there.
# --------------------------------------------------------------------------------------


class _RecallGraph:
    """The four match traversals `recall()` issues, and a count of how many ran.

    `V()` starts a fresh chain, so one instance serves a whole multi-keyword recall and
    `traversals` is the budget for the call rather than for one query. Both halves of
    the assertion are load-bearing: a ranking assertion alone cannot see a per-keyword
    N+1, and a count alone cannot see a collapse that quietly changes what ranks.

    Rows are flat dicts. A Claim carries `container` — the `session_id` of the Session
    that CONTAINS it, or `None` for a knowledge claim, which is the whole of the
    `in_e("CONTAINS")` / `not_(in_e("CONTAINS"))` split the reader draws on.
    """

    def __init__(self, rows):
        self.rows = rows
        self.traversals = 0

    def V(self, vertex_id=None):
        return _RecallChain(self)


class _RecallChain:
    """One traversal. Steps accumulate; `to_list` materializes and is counted."""

    def __init__(self, graph):
        self._graph = graph
        self._label = None
        self._filters = []
        self._hopped = False
        self._uncontained = False
        self._id_only = False
        self._value_keys = ()

    def has_label(self, label):
        # After `in_e(...).out_v()` the label names the container, and only a Session
        # contains a Claim — so the second `has_label` is already implied by the row
        # shape and must not overwrite the label the scan started from.
        if not self._hopped:
            self._label = label
        return self

    def has(self, key, value):
        self._filters.append((key, value))
        return self

    def in_e(self, label):
        assert label == "CONTAINS", label
        return self

    def out_v(self):
        self._hopped = True
        return self

    def not_(self, traversal):
        # Read the branch off the bytecode rather than re-implementing `not_`, the way
        # the `or_` doubles above do. The only branch the reader passes is `in_e`.
        steps = [step[0] for step in traversal.bytecode.step_instructions]
        assert steps == ["inE"], steps
        self._uncontained = True
        return self

    def id_(self):
        self._id_only = True
        return self

    def value_map(self, *keys):
        self._value_keys = keys
        return self

    def values(self, key):
        self._values_key = key
        return self

    @staticmethod
    def _satisfies(row, key, value):
        actual = str(row.get(key, ""))
        operator = getattr(value, "operator", None)
        if operator == "within":
            return actual in value.value
        if operator == "regex":
            return re.search(value.value, actual) is not None
        return actual == str(value)

    def to_list(self):
        self._graph.traversals += 1
        rows = [
            row for row in self._graph.rows
            if row["label"] == self._label
            and all(self._satisfies(row, key, value) for key, value in self._filters)
        ]
        if self._uncontained:
            rows = [row for row in rows if not row.get("container")]
        if self._hopped:
            return [{"session_id": [row["container"]]}
                    for row in rows if row.get("container")]
        if self._id_only:
            return [row["id"] for row in rows]
        if getattr(self, "_values_key", None):
            return [row.get(self._values_key, "") for row in rows]
        return [{key: [row.get(key, "")] for key in self._value_keys} for row in rows]


def _stub_loaders(monkeypatch):
    """Replace the three result loaders with recorders that issue no traversals.

    What is under test here is selection and ordering, not rendering — and the loaders
    are the only other thing in `recall()` that touches the graph, so stubbing them is
    what makes the traversal count read as the match budget rather than a mixture of
    matching and rendering.
    """
    from thalamus.substrate import reader

    monkeypatch.setattr(reader, "_load_chunk_result", lambda g, vid: ("chunk", vid))
    monkeypatch.setattr(reader, "_load_knowledge_result", lambda g, vid: ("claim", vid))
    monkeypatch.setattr(
        reader, "_load_session_result",
        lambda g, sid, relevance, scope, keywords=None: ("session", sid, relevance),
    )


_RECALL_ROWS = [
    {"id": "v-s1", "label": "Session", "scope": "main", "session_id": "s1",
     "summary": "Ported the substrate to TinkerGraph and priced the retrieval"},
    {"id": "v-s2", "label": "Session", "scope": "main", "session_id": "s2",
     "summary": "Wired the console retrieval bracket"},
    {"id": "v-s3", "label": "Session", "scope": "other", "session_id": "s3",
     "summary": "TinkerGraph retrieval in another scope entirely"},
    {"id": "v-c1", "label": "Claim", "scope": "main", "container": "s1",
     "description": "TinkerGraph durability is a write-path obligation"},
    {"id": "v-c2", "label": "Claim", "scope": "main", "container": "s2",
     "description": "The retrieval bracket has no codex writer"},
    {"id": "v-k1", "label": "Claim", "scope": "literature", "container": None,
     "description": "Episodic retrieval over TinkerGraph is lexical, not learned"},
    {"id": "v-k2", "label": "Claim", "scope": "literature", "container": None,
     "description": "Retrieval budgets are a cost-utility frontier"},
    {"id": "v-ch1", "label": "Chunk", "scope": "literature",
     "text": "a passage about TinkerGraph and retrieval alike"},
    {"id": "v-ch2", "label": "Chunk", "scope": "literature",
     "text": "a second passage about TinkerGraph and retrieval alike"},
    {"id": "v-ch3", "label": "Chunk", "scope": "literature",
     "text": "a third passage about TinkerGraph and retrieval alike"},
    {"id": "v-ch4", "label": "Chunk", "scope": "literature",
     "text": "retrieval only, one term"},
]


def test_recall_spends_four_traversals_per_keyword(monkeypatch):
    """
    Scenario: a recall whose keywords each scan sessions, claims and chunks

    Verifications:
    - the match phase issues exactly four traversals per keyword
    - a keyword that matches nothing still costs its four

    Pinned as a number because the cost is per keyword and the graph is scanned once
    for each: the Chunk tier alone was measured at 65% of all MCP graph time, and a
    six-keyword recall pays six full vertex scans of it before returning anything.
    None of that is visible in a result assertion, so a change to the budget — in
    either direction — has to move this line deliberately.
    """
    _stub_loaders(monkeypatch)
    from thalamus.substrate.reader import recall

    graph = _RecallGraph(_RECALL_ROWS)
    recall(graph, "tinkergraph retrieval", knowledge_scopes=["literature"])
    assert graph.traversals == 4 * 2

    graph = _RecallGraph(_RECALL_ROWS)
    recall(graph, "tinkergraph retrieval nothingmatchesthis",
           knowledge_scopes=["literature"])
    assert graph.traversals == 4 * 3


def test_recall_ranks_chunks_first_then_the_mixed_session_and_knowledge_window(monkeypatch):
    """
    Scenario: every tier matches the same two keywords

    Verifications:
    - chunks lead the result list and are capped at `_CHUNK_WINDOW_CAP`
    - knowledge claims and sessions share the remaining window
    - episodic matching stays inside `scope`; knowledge reaches `knowledge_scopes`
    - the relevance line names only the terms a session actually hit

    This is the ordering half of the regression net. The chunk cap and the mixed window
    are separate mechanisms that both decide what a caller sees, and any collapse of the
    per-keyword loop moves the hit sets that both of them rank on.
    """
    _stub_loaders(monkeypatch)
    from thalamus.substrate.reader import recall

    graph = _RecallGraph(_RECALL_ROWS)
    results = recall(graph, "tinkergraph retrieval", limit=4,
                     knowledge_scopes=["literature"])

    kinds = [r[0] for r in results]
    assert kinds[:2] == ["chunk", "chunk"], "chunks lead, and only two of the three"
    assert set(kinds[2:]) == {"claim", "session"}

    chunks = {r[1] for r in results if r[0] == "chunk"}
    assert chunks <= {"v-ch1", "v-ch2", "v-ch3"}, "v-ch4 hit one keyword, under the floor"

    sessions = [r for r in results if r[0] == "session"]
    assert [r[1] for r in sessions] == ["s1"], "s2 hit one keyword; s3 is out of scope"
    assert sessions[0][2] == "matched on: tinkergraph, retrieval"

    assert {r[1] for r in results if r[0] == "claim"} == {"v-k1"}, "v-k2 hit one keyword"


def test_recall_holds_a_multi_keyword_query_to_the_match_floor(monkeypatch):
    """
    Scenario: no candidate hits more than one term of a three-term query

    Verifications:
    - a candidate hit by a single term of a multi-term query does not rank
    - a single-keyword query is untouched by the floor

    The floor is about queries whose breadth outruns their intent: priced traces showed
    single-keyword OR-matches pulling neighbour-project sessions that were then ignored.
    Narrowing it to nothing would restore that; applying it to a single-term query would
    make the narrowest recalls return nothing at all.
    """
    _stub_loaders(monkeypatch)
    from thalamus.substrate.reader import recall

    graph = _RecallGraph(_RECALL_ROWS)
    broad = recall(graph, "codex frontier obligation", limit=5,
                   knowledge_scopes=["literature"])
    assert broad == [], "every candidate hit exactly one of the three terms"

    graph = _RecallGraph(_RECALL_ROWS)
    narrow = recall(graph, "bracket", limit=5, knowledge_scopes=["literature"])
    assert [r[1] for r in narrow if r[0] == "session"] == ["s2"]


def test_memory_result_renders_stored_claim_fields_beside_the_description():
    """
    Scenario: A recalled decision carries the rationale and outcome distillation
    stored on it; a recalled solution carries its approach and did not work

    Measured 2026-09-01 on the designer scope: every decision carried a stored
    rationale and none was rendered, so the reason an alternative lost sat on the
    very claim recall returned and never reached the agent (lab/067 §7b).

    Verifications:
    - rationale, outcome and approach render as indented sub-lines under the claim
    - `worked` renders only when False; True is the schema default and says nothing
    - a claim without the fields renders exactly as before
    """
    from thalamus.substrate.reader import MemoryResult

    result = MemoryResult(
        session_id="s1",
        summary="A session",
        timestamp="2026-09-01T00:00:00",
        tool="claude_code",
        project="thalamus",
        details=[
            {
                "kind": "decision",
                "description": "Chose the carry arm",
                "node_id": "scope:designer:claim:aaaa",
                "rationale": "The cut arm never tells the viewer the object is the same",
                "outcome": "carry delivered as the primary film",
            },
            {
                "kind": "solution",
                "description": "Widened the shutter",
                "node_id": "scope:designer:claim:bbbb",
                "approach": "Edited r3layout.ts",
                "worked": False,
            },
            {
                "kind": "solution",
                "description": "Bumped the font size",
                "node_id": "scope:designer:claim:cccc",
            },
        ],
    )

    text = result.format()
    lines = text.splitlines()

    assert "- **decision** `scope:designer:claim:aaaa`: Chose the carry arm" in lines
    assert "  - _rationale:_ The cut arm never tells the viewer the object is the same" in lines
    assert "  - _outcome:_ carry delivered as the primary film" in lines
    assert "  - _approach:_ Edited r3layout.ts" in lines
    assert "  - _worked:_ false" in lines
    assert text.count("_worked:_") == 1
    # The field-less claim renders on one line and nothing follows it.
    idx = lines.index("- **solution** `scope:designer:claim:cccc`: Bumped the font size")
    assert idx == len(lines) - 1


def test_detail_selection_matches_on_description_not_on_stored_fields():
    """
    Scenario: A claim's rationale contains the query term but its description
    does not

    The match floor and detail cap were tuned on description-only text
    (recall-strategy: the floor cuts no fan-out, the cap 8%, query shape 28%).
    The stored fields ride along for rendering; they must not widen what a
    query selects, or those measured dials move.
    """
    from thalamus.substrate.reader import _select_details

    details = [
        {
            "kind": "decision",
            "description": "Chose the carry arm",
            "node_id": "v1",
            "rationale": "gremlin was the wrong tool here",
        },
        {"kind": "decision", "description": "Chose a gremlin recipe", "node_id": "v2"},
    ]
    selected = _select_details(details, ["gremlin"])
    full = [d["node_id"] for d in selected if d.get("node_id")]
    assert full == ["v2"]
    # The rationale survives selection on the claim that was selected for its
    # description, so rendering can show it.
    both = _select_details(details, ["carry", "gremlin"])
    kept = {d["node_id"]: d for d in both if d.get("node_id")}
    assert kept["v1"]["rationale"] == "gremlin was the wrong tool here"


def test_recall_renders_what_a_claim_reasoned_with_and_never_prices_it_as_returned():
    """
    Scenario: A recalled decision carries two USES edges — a literature claim sync
    verified as served and a chunk it found unserved — and a solution carries a
    rejected alternative and an edge sync has not stamped

    Verifications:
    - each edge renders as one line under its claim, with the served/not served/
      unchecked reading of `verified` and the reason when there is one
    - the target ID is rendered WITHOUT backticks, so the trace tap does not read it
      as a node this retrieval put into context — otherwise a citation line would be
      attributed as if the agent had seen the target's text, and `eval sync` would
      then verify the very edge the line cites
    - a reference on the elided stub renders nothing: the stub has no node_id
    """
    from datetime import datetime, timezone

    from thalamus.eval.traces import TraceEvent
    from thalamus.substrate.reader import MemoryResult, _attach_uses

    details = [
        {"kind": "decision", "description": "Chose the carry arm",
         "node_id": "scope:designer:claim:aaaa"},
        {"kind": "solution", "description": "Widened the shutter",
         "node_id": "scope:designer:claim:bbbb"},
        {"kind": "elided", "description": "3 more claim(s) in this session"},
    ]
    rows = [
        {"claim": "scope:designer:claim:aaaa", "target": "scope:literature:claim:1111",
         "role": "reason", "reason": "", "verified": True, "verified_by": "scope:designer:trace:t1"},
        {"claim": "scope:designer:claim:aaaa", "target": "scope:literature:chunk:2222-0003",
         "role": "reason", "reason": "", "verified": False, "verified_by": ""},
        {"claim": "scope:designer:claim:bbbb", "target": "scope:designer:claim:3333",
         "role": "rejected", "reason": "the cut arm never shows the object is the same",
         "verified": "", "verified_by": ""},
        {"claim": "scope:designer:claim:bbbb", "target": "scope:literature:claim:4444",
         "role": "reason", "reason": "", "verified": "", "verified_by": ""},
    ]
    _attach_uses(details, rows)

    assert "uses" not in details[2]
    assert details[0]["uses"][0]["verified_by"] == "scope:designer:trace:t1"

    text = MemoryResult(
        session_id="s1", summary="A session", timestamp="2026-09-02T00:00:00",
        tool="claude_code", project="thalamus", node_id="scope:designer:session:s1",
        details=details,
    ).format()
    lines = text.splitlines()

    assert "  - _uses:_ scope:literature:claim:1111 _[served]_" in lines
    assert "  - _uses:_ scope:literature:chunk:2222-0003 _[not served]_" in lines
    assert ("  - _rejected:_ scope:designer:claim:3333 — "
            "the cut arm never shows the object is the same [scope:designer:claim:3333]") in lines
    assert "  - _uses:_ scope:literature:claim:4444 _[unchecked]_" in lines

    event = TraceEvent(
        ts=datetime.now(timezone.utc), session_id="s", cwd="",
        tool="memory_recall", tool_response=text,
    )
    assert event.returned_node_ids() == [
        "scope:designer:session:s1",
        "scope:designer:claim:aaaa",
        "scope:designer:claim:bbbb",
    ]


def test_rejected_options_render_under_their_decision_and_outcome_kind_beside_its_solution():
    """
    Scenario: A session containing a decision, the alternative it rejected (a claim
    of kind `designer/rejected`), and a solution that was reversed

    Verifications:
    - the rejected claim is not a detail of its own and is not counted by the
      elision stub: it renders as the decision's `_rejected:_` line, with its text
    - `outcome_kind` renders beside the solution like the other stored fields
    - `anchors` is projected onto the detail, not rendered
    """
    from gremlin_python.process.traversal import T

    from thalamus.substrate import reader

    children = [
        {T.id: "scope:designer:claim:d1", T.label: "Claim", "kind": ["decision"],
         "description": ["Chose the carry arm"], "rationale": ["continuity"]},
        {T.id: "scope:designer:claim:r1", T.label: "Claim", "kind": ["designer/rejected"],
         "description": ["the cut arm"], "anchors": ["u1,u2"]},
        {T.id: "scope:designer:claim:s1", T.label: "Claim", "kind": ["solution"],
         "description": ["Widened the shutter"], "approach": ["edit"], "worked": ["false"],
         "outcome_kind": ["reversed"], "anchors": ["u3"]},
    ]
    uses = [
        {"claim": "scope:designer:claim:d1", "target": "scope:designer:claim:r1",
         "target_text": "the cut arm", "role": "rejected",
         "reason": "never shows the object is the same", "verified": "", "verified_by": ""},
    ]

    class _Graph:
        def V(self, *_a):
            return self

        def has_label(self, *_a):
            return self

        def has(self, *_a):
            return self

        def value_map(self, *_a):
            return self

        def out(self, *_a):
            return self

        def to_list(self):
            return [{"session_id": ["s1"], "summary": ["A session"], "timestamp": ["t"],
                     "tool": ["claude_code"], "project": ["thalamus"], "scope": ["designer"]}]

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(reader, "_uses_rows", lambda g, session_vid: uses)
    graph = _Graph()
    calls = {"n": 0}

    def to_list():
        calls["n"] += 1
        if calls["n"] == 1:
            return _Graph().to_list()
        return children

    graph.to_list = to_list
    try:
        result = reader._load_session_result(graph, "s1", "", "designer", keywords=[])
    finally:
        monkeypatch.undo()

    kinds = [d["kind"] for d in result.details]
    assert kinds == ["decision", "solution"]
    assert result.details[1]["anchors"] == "u3"
    text = result.format()
    lines = text.splitlines()
    assert ("  - _rejected:_ the cut arm — never shows the object is the same "
            "[scope:designer:claim:r1]") in lines
    assert "  - _outcome_kind:_ reversed" in lines
    assert "u3" not in text


def test_a_room_puts_its_matched_sessions_first_outside_the_limit(monkeypatch):
    """
    Scenario: the caller is in a room, and one session the query matched was held there

    Verifications:
    - the room's matched session leads, labelled as the room's, and is not repeated
      in the window below it
    - the window below is the one the query gets without a room, less that session
    - a session of the room the query did not match well enough is not added
    - a room the query matched nothing from adds nothing and costs one lookup
    - `room_only` returns the room's window alone

    The room window ranks only what the query already matched, under the same floor, so
    a room cannot put its conclusions in front of a query they do not answer.
    """
    _stub_loaders(monkeypatch)
    from thalamus.substrate.reader import recall

    rows = [{**r, "room": "lab"} if r.get("session_id") in ("s1", "s2") else r for r in _RECALL_ROWS]
    graph = _RecallGraph(rows)
    results = recall(graph, "tinkergraph retrieval", limit=4, knowledge_scopes=["literature"], room="lab")
    assert results[0] == ("session", "s1", "from this room (`lab`), earlier · matched on: tinkergraph, retrieval")
    assert [r for r in results[1:] if r[0] == "session"] == [], "s1 is not repeated; s2 is under the floor"
    assert graph.traversals == 4 * 2 + 1
    plain = recall(_RecallGraph(rows), "tinkergraph retrieval", limit=4, knowledge_scopes=["literature"])
    assert results[1:] == [r for r in plain if r[0] != "session"], "the rest is the window without s1"

    graph = _RecallGraph(rows)
    elsewhere = recall(graph, "tinkergraph retrieval", limit=4, knowledge_scopes=["literature"], room="other")
    assert ("session", "s1", "matched on: tinkergraph, retrieval") in elsewhere

    graph = _RecallGraph(rows)
    assert recall(graph, "tinkergraph retrieval", room="lab", room_only=True) == [results[0]]

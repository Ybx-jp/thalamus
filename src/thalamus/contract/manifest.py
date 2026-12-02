"""Expert manifests — the contract surface a federated subgraph publishes.

A manifest declares what a scope is, what its feeds may write, and where its content
may come from. The one-sentence test: a new expert plugs in by conforming
to the contract, with zero bespoke glue — concretely, expert #2 should be a new YAML
file under config/experts/ and nothing else.

The manifest is deliberately an operator-owned file, not a graph node: it is tier-0
configuration (curation decisions), and tier-0 lives outside what any feed or model
can write.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError

from thalamus.contract.capabilities import (
    BUDGET,
    COST,
    DIMENSIONS,
    INHERIT,
    Dimension,
    Preset,
    read_presets,
)
from thalamus.contract import paths
from thalamus.contract.ontology import MAIN_SCOPE


@dataclass(frozen=True)
class ClaimRejection:
    """One claim that left a batch at the contract gate, and why.

    Retained rather than discarded: the extraction is already paid for, and a
    rejection nobody records is a measurement nobody can make. `triage` is
    `unsalvageable` or `ambiguous` — a `recoverable` claim is repaired and kept, so it
    is never a rejection.
    """

    index: int
    kind: str
    description: str
    triage: str
    reason: str

    def as_row(self) -> dict:
        """A plain dict, for a ledger that must not import the contract."""
        return {
            "index": self.index,
            "kind": self.kind,
            "description": self.description,
            "triage": self.triage,
            "reason": self.reason,
        }


def _claim_kind_key(kind: str) -> str:
    """The comparison key a claim kind normalizes onto: leaf, lowercased, singular.

    Namespace and plural are spelling; the leaf is what names the kind. Kept narrow
    on purpose — a looser normalizer would start guessing, and a guess here silently
    files a claim under a kind the document did not support.
    """
    leaf = kind.strip().rsplit("/", 1)[-1].strip().lower()
    return leaf[:-1] if len(leaf) > 1 and leaf.endswith("s") else leaf


class WriteBoundary(BaseModel):
    """Paths a scope's own sessions may not edit — the role boundary made structural.

    MAST names "Disobey Role Specification" as a distinct failure mode, at 1.5%
    prevalence against 11.8% for disobeying the *task* specification
    (`scope:literature:claim:d675b5b74b2cdd34`). Its ChatDev repair is **not** a
    warrant for preferring a hook to prose, and was read that way here until
    2026-08-15: the +9.4% (`scope:literature:claim:db0928fe2cfd3616`) came from
    "refining role-specific prompts to enforce hierarchy and role adherence," and the
    paper reports the same figure for improving role specifications alone, with the
    same user prompt and model (`scope:literature:claim:88a0a8431c91e57e`). A
    well-stated role is what that study measured working.

    The warrant for this field is first-party instead, and narrower: a `domain`
    paragraph is advisory to the session it binds, and the scope most likely to read
    past it is the one whose charter the boundary contradicts. Measured over 1,132
    subagent tool calls, environment-only scope resolution named the right scope 6.4%
    of the time — a boundary nobody can resolve is not a boundary. This field is
    declared tier-0 beside the rest of the contract and enforced by the `role-guard`
    PreToolUse hook, as defence in depth over the `domain` statement, never instead
    of it. A scope whose defining property is a *grant* rather than a deny has no
    field here at all and states it in `domain` (`frontend`).

    Patterns match the **absolute** POSIX path of the file being written, via
    `fnmatch`, so `*` crosses `/`: `*.py` denies every Python file anywhere, and
    `*/src/*` denies any conventionally-laid-out source tree. Matching the absolute
    path is what lets the boundary survive `thalamus spawn --dir` into another
    repository, where nothing repo-relative would resolve.

    The under-enforcement is named rather than closed: a repository that does not
    put implementation under `src/` escapes a `*/src/*` deny. The guard is
    defence-in-depth over a boundary the operator also states in `domain`, and the
    standing trade applies — a false positive teaches route-around, which
    costs more than a miss.

    `allow_globs` is the narrow instrument for the one case a deny list reads wrongly:
    a scope whose *artifact* is source code, where the file constitutes the deliverable
    rather than implementing it. The alternative is to drop the extension from
    `deny_globs`, which buys that one tree by unbinding the boundary everywhere — the
    exact failure the boundary exists to prevent. An allow entry names the tree
    instead, so the same extension stays denied outside it.

    Evaluated **before** the denies, because the other order cannot express an
    exception: a deny that already matched has nothing left to exempt it. That makes
    an allow entry strictly widening, so it is written per scope and never defaulted.

    `deny_repositories` bounds by place rather than by file type: any path inside a
    git work tree is denied, and so is a `Bash` command that runs a git subcommand
    which changes a repository (`denies_command`). It is for a scope whose output is
    allowed to include scripts as long as nothing it writes lands in a repository: the
    scripts it needs stay outside any work tree, and what it hands over is applied by
    the scope that owns the code. The command half is a command-word match, not a
    parse of what the shell writes: `cat > repo/file` and a script that runs git for
    it both pass, so it closes the commit route and leaves working-tree writes through
    Bash a named miss.
    """
    model_config = ConfigDict(extra="forbid")


    allow_globs: list[str] = Field(
        default_factory=list,
        description=(
            "fnmatch patterns over the absolute POSIX path; a match exempts the "
            "path from deny_globs"
        ),
    )
    deny_globs: list[str] = Field(
        default_factory=list,
        description="fnmatch patterns over the absolute POSIX path; a match blocks the write",
    )
    deny_repositories: bool = Field(
        False,
        description=(
            "deny every path inside a git work tree, and every Bash command that runs "
            "a repository-changing git subcommand; allow_globs still exempt a path"
        ),
    )
    reason: str = Field(
        "", description="Shown to the blocked session — why this scope does not write here"
    )

    @property
    def declared(self) -> bool:
        """Whether this boundary denies anything at all."""
        return bool(self.deny_globs) or self.deny_repositories

    def denies(self, file_path: str) -> str | None:
        """The pattern that blocks this path, or None. Empty globs deny nothing.

        Both spellings of the file are matched (`paths.write_spellings`): the path as
        given and the file it resolves to. A deny on either blocks, and an allow
        exempts only when it covers both, so neither a `..` nor a symlink reads a
        denied file as an allowed one.
        """
        if not file_path:
            return None
        targets = paths.write_spellings(file_path)
        if self.allow_globs and all(
                any(fnmatch(t, pattern) for pattern in self.allow_globs) for t in targets):
            return None
        for pattern in self.deny_globs:
            if any(fnmatch(t, pattern) for t in targets):
                return pattern
        if self.deny_repositories:
            for target in targets:
                root = repository_root(target)
                if root is not None:
                    return f"git work tree {root}"
        return None

    def denies_command(self, command: str) -> str | None:
        """The git subcommand in this Bash command that changes a repository, or None.

        Only under `deny_repositories`. Spelled `git <subcommand>` so a blocked session
        sees which word fired.
        """
        if not self.deny_repositories or not command:
            return None
        match = _GIT_WRITE.search(command)
        return f"git {match.group('sub')}" if match else None


#: The git subcommands that change a repository's history, index, refs or working
#: tree. Reads (`status`, `log`, `diff`, `show`, `grep`, `blame`, `fetch`, `branch`,
#: `tag`, `worktree list`) are absent, because a scope bounded off repositories still
#: needs to read them.
_GIT_WRITE_SUBCOMMANDS = (
    "add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "commit-tree",
    "merge", "mv", "pull", "push", "rebase", "reset", "restore", "revert", "rm",
    "stash", "switch", "update-index", "update-ref",
)

#: `git` at a command position (start of line, or after `;`, `&`, `|`, `(`, a
#: backtick, `$(`, or leading `VAR=value` assignments), then any global options, then
#: a write subcommand. `worktree` is matched only with a verb that changes something.
_GIT_WRITE = re.compile(
    r"(?:^|[;&|(`\n]|\$\()\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
    r"(?:\S*/)?git"
    r"(?:\s+(?:-C|-c|--git-dir|--work-tree|--namespace)\s+\S+"
    r"|\s+--?[A-Za-z][\w-]*(?:=\S+)?)*"
    r"\s+(?P<sub>" + "|".join(re.escape(s) for s in _GIT_WRITE_SUBCOMMANDS)
    + r"|worktree\s+(?:add|remove|move|prune|repair))(?=\s|$|[;&|)])",
    re.MULTILINE,
)


def repository_root(path: str) -> str | None:
    """The git work tree containing `path`, or None.

    A `.git` entry in the path's own directory or any ancestor marks one: a directory
    for a main checkout, a file for a linked worktree or a submodule. The path need
    not exist yet; a file about to be created is inside the tree its parent is in.
    """
    current = Path(path)
    for directory in (current, *current.parents):
        if (directory / ".git").exists():
            return directory.as_posix()
    return None


class CapabilityBoundary(BaseModel):
    """Tools and named skills a scope's sessions may not invoke.

    The same structural answer as `WriteBoundary`, on the same warrant recorded
    there, applied to capability rather than to path. It instantiates what the
    Agentverse gap analysis names as two High
    gaps in agent platforms — no capability permissions (cloud analogue: IAM
    least-privilege) and no policy engine (cloud analogue: org SCPs), arXiv
    2606.20570 — for one set of experts rather than for a platform.

    **Omission does not mean unbounded, unlike `WriteBoundary`.** The operator's
    decision here was made once for every expert, so the default lives in
    `EXPERT_CAPABILITY_DEFAULT` and a manifest that declares nothing inherits it;
    an explicit block overrides it, and an explicit empty block is the opt-out.
    Three states, each with a written meaning — LSP's rule for omitted capability
    properties (`scope:architect:claim:5d76e83a27802b2f`). The defaults differ
    because the spaces do: path-space is infinite and project-specific, so a
    default deny over paths is unwritable, while tool- and skill-space are small
    and enumerable.

    Patterns are fnmatch, matching as `WriteBoundary` does so the contract has one
    matching semantics rather than two. Glob rather than equality because the skill
    namespace is owned upstream: `artifact-*` survives a rename to
    `artifact-design-web`, and `frontend-design*` matches the plugin-prefixed form
    (`frontend-design:frontend-design`) that an exact list would already miss.

    The residual is named rather than closed: a skill this list has never heard of
    is permitted, silently and in the permissive direction, because a boundary that
    is never hit looks identical to one that is respected. Reading a `SKILL.md`
    with `Read` also reaches the procedure without a `Skill` call, and no tool-name
    matcher can see that.

    `allow_tools` inverts that residual, deliberately, for a namespace that is
    first-party and actively growing rather than upstream-owned and stable: an MCP
    server's tool surface. `deny_tools=["mcp__penpot__*"]` denies every tool a
    Penpot MCP server exposes, and `allow_tools` names the specific ones a scope may
    still call — the read/comment surface for `frontend`, architect consultation
    ticket `ca061c54581c4698`. The direction is reversed on purpose: for `Artifact`
    and the design skills, an unrecognised name should fall through permitted
    (the residual above), because that namespace belongs to Anthropic or a skill
    author and a boundary that broke on every upstream rename would teach
    route-around. For a scope's own MCP server, the opposite failure is the
    dangerous one — a tool the *server* adds later (a new `create_*` or `modify_*`)
    must default to blocked for a scope that may only read and comment, not fall
    through to permitted the way an unrecognised skill does. `allow_tools` is
    consulted only once `deny_tools` has already matched, so it narrows a deny; it
    never grants a tool nothing else denies.
    """
    model_config = ConfigDict(extra="forbid")


    deny_tools: list[str] = Field(
        default_factory=list,
        description="fnmatch patterns over the tool name; a match blocks the call",
    )
    deny_skills: list[str] = Field(
        default_factory=list,
        description="fnmatch patterns over the invoked skill's name",
    )
    allow_tools: list[str] = Field(
        default_factory=list,
        description="fnmatch patterns over the tool name; a match un-blocks a call "
        "that deny_tools would otherwise deny. Checked only when deny_tools matches — "
        "it narrows a deny, it does not grant on its own.",
    )
    reason: str = Field(
        "", description="Shown to the blocked session — why this scope does not invoke this"
    )

    def denies_skill(self, skill: str) -> str | None:
        """The pattern that blocks this skill, or None.

        A plugin's skill is invoked as `<plugin>:<skill>`, and fnmatch anchors at the
        start of the string, so the bare skill name after the `:` is matched as well
        as the full one: `artifact-*` has to deny `anthropic-skills:artifact-emulator`.
        """
        if not skill:
            return None
        names = (skill, skill.partition(":")[2]) if ":" in skill else (skill,)
        return next((p for p in self.deny_skills
                     if any(fnmatch(name, p) for name in names)), None)

    def denies_tool(self, tool: str) -> str | None:
        """The pattern that blocks this tool, or None.

        `allow_tools` is checked second and only on a match: it carves permitted
        names back out of a deny pattern, so a scope can be handed the read/comment
        slice of an MCP server's tools while the server's write tools — named and
        unnamed, including ones added after this boundary was written — stay denied
        by default.
        """
        if not tool:
            return None
        pattern = next((p for p in self.deny_tools if fnmatch(tool, p)), None)
        if pattern and any(fnmatch(tool, p) for p in self.allow_tools):
            return None
        return pattern


# One decision for every expert, stored once. Six identical manifest blocks would be a
# normalization error, and duplicated declarations have drifted in this codebase
# before — `install.py`'s prose parity claim went stale unnoticed, which is why that
# count is now derived rather than stated. Every pinned expert inherits this;
# `designer` opts out in its own manifest; `main` never reaches the guard.
EXPERT_CAPABILITY_DEFAULT = CapabilityBoundary(
    deny_tools=["Artifact", "mcp__penpot__*", "mcp__claude-artifacts__*"],
    # The claude-artifacts connector publishes the pages `Artifact` does. Its reads are
    # carved back out, as `Artifact`'s `list` is, and anything the server adds later
    # stays denied until it is named here.
    allow_tools=[
        "mcp__claude-artifacts__guide",
        "mcp__claude-artifacts__get_artifact",
        "mcp__claude-artifacts__list_artifacts",
        "mcp__claude-artifacts__read_artifact",
        "mcp__claude-artifacts__read_shared_artifact",
        "mcp__claude-artifacts__list_files",
        "mcp__claude-artifacts__read_file",
        "mcp__claude-artifacts__list_assets",
        "mcp__claude-artifacts__read_asset",
        "mcp__claude-artifacts__read_comments",
        "mcp__claude-artifacts__list_types",
        "mcp__claude-artifacts__describe_type",
    ],
    deny_skills=[
        "artifact-*",
        "frontend-design*",
        "dataviz",
        "author-repo-diagram",
    ],
    reason=(
        "Design is the `designer` scope's deliverable, and a pinned expert that "
        "spends a design budget trades its own charter for presentation. Hand back "
        "a markdown file and its path, and the operator can read or publish it; if "
        "the artifact itself matters, open a thread for `designer`. The Penpot MCP "
        "tools are `designer`'s authoring surface for the same reason and are denied "
        "to every expert for the same charter argument, narrower than the skill/Artifact "
        "denial only in that a scope can carve a slice back out via its own "
        "`allow_tools` — `frontend`'s read/comment grant is the one declared case. "
        "The claude-artifacts connector's publishing tools are `Artifact` by another "
        "name and are denied with it; its read tools are not."
    ),
)


class ExpertManifest(BaseModel):
    # An unknown key refuses the load, here and in both boundary models. Every
    # dimension defaults to "no restriction" when absent, so a key the model dropped
    # silently (`write_boundry:`) would run the scope unbounded while the file still
    # reads as bounded. Omitting a key keeps its documented default (A0209, cites-as-live).
    model_config = ConfigDict(extra="forbid")

    contract: str = "v0"
    scope: str
    name: str
    domain: str = ""
    tier: int = Field(2, description="Origin tier of this expert's content sources")
    claim_kinds: list[str] = Field(
        default_factory=list, description="Namespaced kinds this expert's feeds may write"
    )
    allowlist: list[str] = Field(
        default_factory=list,
        description="Host suffixes ingestion may fetch from. Local files bypass this — "
        "an operator hand-feeding a file IS the curation decision.",
    )
    executor: Literal["claude", "cursor", "codex", "local"] | None = Field(
        None,
        description="Harness that must execute delegated work for this expert. "
        "Absent means the caller's interactive harness; present means generated "
        "interactive agent/profile artifacts are forbidden so the declared route "
        "cannot silently fall back to the parent model.",
    )
    write_boundary: WriteBoundary = Field(
        default_factory=WriteBoundary,
        description="Paths this scope's sessions may not edit. Absent means "
        "unbounded — the honest default for a scope whose role is to write code.",
    )
    cost: str = Field(
        INHERIT,
        description="The name of the `cost` preset this scope's sessions run on — a "
        "model class and an effort level, defined in the config root's "
        "`presets/cost.yaml` and projected by each harness's renderer. Absent means "
        "`inherit`: the caller's model and effort.",
    )
    budget: str = Field(
        INHERIT,
        description="The name of the `budget` preset this scope's sessions run under — "
        "a cap on agentic turns, defined in the config root's `presets/budget.yaml`. "
        "Absent means `inherit`: no cap beyond the harness's own.",
    )
    capability_boundary: CapabilityBoundary | None = Field(
        None,
        description="Tools and skills this scope may not invoke. Absent means "
        "inherit EXPERT_CAPABILITY_DEFAULT — the opposite of write_boundary's default, "
        "because this decision was made once for every expert rather than per scope. "
        "An explicit empty block is the opt-out.",
    )
    reports_to: str = Field(
        MAIN_SCOPE,
        description="The scope this one reports to: `main`, or another declared "
        "expert. Absent means `main`. The roster's chain is checked as a whole by "
        "`contract.reporting`, since one manifest cannot see whether its superior "
        "exists or reports back to it.",
    )
    rules: str = Field(
        "",
        description="Rules that bind this scope and every scope that reports to it, at "
        "any depth. A subordinate's charter carries them after its own `domain` "
        "(`contract.reporting.charter_domain`); its own `rules` add to them, and "
        "nothing it declares removes one.",
    )

    # The selected preset per dimension, resolved against the config root the manifest
    # was loaded from. A preset is defined beside the manifests rather than inside
    # them, so the name cannot be checked by the model alone.
    _presets: dict[str, Preset] = PrivateAttr(default_factory=dict)
    # The config root this manifest was loaded from, so the superiors whose `rules`
    # reach its charter are read from the same root rather than the default one.
    _base: Path | None = PrivateAttr(None)

    def preset(self, dimension: Dimension) -> Preset:
        if dimension.key not in self._presets:
            self._presets[dimension.key] = resolve_preset(
                dimension, getattr(self, dimension.key)
            )
        return self._presets[dimension.key]

    @property
    def cost_preset(self) -> Preset:
        return self.preset(COST)

    @property
    def budget_preset(self) -> Preset:
        return self.preset(BUDGET)

    @property
    def effective_capability_boundary(self) -> CapabilityBoundary:
        """What actually binds this scope — the declared block, or the expert default.

        Read this rather than the field: the field's `None` is a real third state,
        and a caller that treats it as an empty boundary silently unbinds every
        scope that never declared one, which is all of them but `designer`.
        """
        if self.capability_boundary is not None:
            return self.capability_boundary
        return EXPERT_CAPABILITY_DEFAULT

    def allows(self, origin: str) -> bool:
        """Is this origin inside the allowlist? Non-URL origins are operator-fed."""
        parsed = urlparse(origin)
        if parsed.scheme not in ("http", "https"):
            return True
        host = (parsed.hostname or "").lower()
        return any(
            host == suffix or host.endswith(f".{suffix}")
            for suffix in (s.lower().lstrip(".") for s in self.allowlist)
        )

    def triage_claim_kind(self, kind: str) -> tuple[str, str]:
        """Classify one claim's kind against this manifest. Returns (verdict, repair).

        Deterministic by construction — no model call. Triage runs on the failure
        path, and a model-driven classifier would spend there the same thing partial
        acceptance exists to stop spending.

        Verdicts:

        - `declared` — legal as written; `repair` is the kind itself.
        - `recoverable` — the kind normalizes onto exactly one declared kind by case,
          leaf and plural, so `finding`, `literature/findings` and `episodic/Finding`
          all land on `literature/finding`. `repair` is that declared kind. The rename
          needs no judgement: the leaf already names the declared kind and only its
          spelling or namespace is wrong.
        - `ambiguous` — the leaf names nothing this manifest declares, or names more
          than one. `repair` is empty and a person decides. `literature/concept` is the
          case this bucket was measured on: `concept` is a real ontology kind but an
          **Entity** kind, so neither repair is mechanical — converting the claim to an
          Entity discards a sentence-long description for a name, and coercing it to
          finding or technique is the semantic call the manifest declaration exists to
          govern.

        A manifest declaring no claim kinds governs no vocabulary, so every kind is
        `declared`.
        """
        declared = list(self.claim_kinds)
        if not declared or kind in declared:
            return "declared", kind
        key = _claim_kind_key(kind)
        matches = [d for d in declared if _claim_kind_key(d) == key] if key else []
        if len(matches) == 1:
            return "recoverable", matches[0]
        return "ambiguous", ""

    def triage_claims(
        self, claims
    ) -> tuple[list, list[tuple[int, str, str]], list[ClaimRejection]]:
        """Partial acceptance at claim granularity. Returns (kept, repairs, rejected).

        The third layer of a rule this path already applies twice: per extracted item
        (e470620) and per chunk (`ingest.py`), one malformed unit costs its own unit
        and never the ones beside it. The contract gate was the layer that still
        refused whole, so one mistyped claim discarded a paid extraction — measured
        2026-08-22 on Miller 1956 into `designer`, where 30 conforming claims were
        thrown away with the one that was not.

        `kept` carries repaired kinds already applied. `repairs` is
        `(index, from_kind, to_kind)` per rename. `rejected` is every claim that left
        the batch, which the caller must retain and report — a claim dropped quietly is
        the failure this exists to stop.

        Duplicates are **not** a rejection here. Two chunks reporting the same finding
        is a fact about the document that `merge_extractions` keeps on purpose, and the
        contract has never refused one; dropping them here would be a new rule wearing
        triage's clothes rather than a triage of an existing refusal.

        Only claim-*level* failures are triaged. A batch whose scope or origin is wrong
        is unsalvageable whole, and `check_batch` still refuses it entire.
        """
        kept: list = []
        repairs: list[tuple[int, str, str]] = []
        rejected: list[ClaimRejection] = []
        for index, claim in enumerate(claims):
            if not (claim.description or "").strip():
                rejected.append(
                    ClaimRejection(
                        index=index,
                        kind=claim.kind,
                        description=claim.description or "",
                        triage="unsalvageable",
                        reason="claim has no description — nothing is asserted, and "
                        "nothing a rule or a person could recover",
                    )
                )
                continue
            verdict, repair = self.triage_claim_kind(claim.kind)
            if verdict == "declared":
                kept.append(claim)
            elif verdict == "recoverable":
                repairs.append((index, claim.kind, repair))
                kept.append(claim.model_copy(update={"kind": repair}))
            else:
                rejected.append(
                    ClaimRejection(
                        index=index,
                        kind=claim.kind,
                        description=claim.description,
                        triage="ambiguous",
                        reason=f"kind `{claim.kind}` names nothing the `{self.scope}` "
                        f"manifest declares ({', '.join(sorted(self.claim_kinds))}) and "
                        "does not normalize onto one; a person decides",
                    )
                )
        return kept, repairs, rejected

    def check_batch(self, batch) -> list[str]:
        """Manifest-level obligations, on top of conformance.check_knowledge.

        The claim-kind loop is a backstop for callers that do not triage first. A
        caller that ran `triage_claims` arrives with every claim declared, so what this
        can still refuse is batch-level — a scope mismatch or an off-allowlist origin —
        and both are unsalvageable whole.
        """
        issues: list[str] = []
        if batch.scope != self.scope:
            issues.append(
                f"Batch is for scope `{batch.scope}` but this manifest governs "
                f"`{self.scope}`"
            )
        origin = batch.source.origin or ""
        if origin and not self.allows(origin):
            issues.append(
                f"Origin not allowlisted for `{self.scope}`: {origin} — "
                "curation is the gate; edit the manifest's allowlist if this source "
                "belongs (config/experts/)"
            )
        declared = set(self.claim_kinds)
        if declared:
            for claim in batch.claims:
                if claim.kind not in declared:
                    issues.append(
                        f"Claim kind `{claim.kind}` is not declared by the "
                        f"`{self.scope}` manifest ({', '.join(sorted(declared))})"
                    )
        return issues


def config_root(base: Path | None = None) -> Path:
    """The tier-0 configuration directory — manifests and anything beside them.

    `base` when given, else `paths.config_root()`: THALAMUS_CONFIG_DIR, then the
    checkout's `config/`, then `~/.thalamus/config` for an installed wheel.
    """
    return base or paths.config_root()


def experts_dir(base: Path | None = None) -> Path:
    return config_root(base) / "experts"


def load_manifest(scope: str, base: Path | None = None) -> ExpertManifest:
    path = experts_dir(base) / f"{scope}.yaml"
    if not path.is_file():
        available = ", ".join(sorted(available_scopes(base))) or "(none)"
        raise FileNotFoundError(
            f"No manifest for scope `{scope}` at {path}. Available: {available}"
        )
    try:
        manifest = ExpertManifest(**yaml.safe_load(path.read_text()))
    except ValidationError as exc:
        # Named, because every launch path loads every manifest (`write_all_agents`),
        # so one scope's misspelled key stops them all and the message has to say where.
        raise ValueError(f"{path}: {exc}") from exc
    if manifest.scope != scope:
        raise ValueError(f"{path} declares scope `{manifest.scope}`, not `{scope}`")
    manifest._base = base
    for dimension in DIMENSIONS.values():
        try:
            manifest._presets[dimension.key] = resolve_preset(
                dimension, getattr(manifest, dimension.key), base
            )
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    return manifest


def presets_file(dimension: Dimension, base: Path | None = None) -> Path:
    return config_root(base) / "presets" / f"{dimension.key}.yaml"


def resolve_preset(dimension: Dimension, name: str, base: Path | None = None) -> Preset:
    """The named preset of `dimension`, from the presets file under the config root.

    The file is read even for `inherit`, so a bad preset fails the first manifest load
    after it is written rather than waiting for a scope to select it."""
    return dimension.resolve(name, read_presets(dimension, presets_file(dimension, base)))


def available_scopes(base: Path | None = None) -> list[str]:
    directory = experts_dir(base)
    if not directory.is_dir():
        return []
    return sorted(path.stem for path in directory.glob("*.yaml"))

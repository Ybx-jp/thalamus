"""The role boundary — a scope's charter made structural rather than textual.

Two surfaces, tested separately because they fail differently. `WriteBoundary`
decides whether a path is inside a scope's charter; `role-guard.sh` decides whether
a session gets to write it. The first is pure and cheap to assert. The second has to
survive a hook's operating conditions — the wrong scope, an unreadable manifest, a
tool it does not govern — where the required behavior is usually *do nothing*, and a
guard that fails closed on a missing file would break every edit in every session.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from thalamus.contract.manifest import (
    EXPERT_CAPABILITY_DEFAULT,
    CapabilityBoundary,
    ExpertManifest,
    WriteBoundary,
    available_scopes,
    load_manifest,
)
from thalamus.harness.install import HOOK_WIRING

HOOKS = Path(__file__).resolve().parents[1] / "src" / "thalamus" / "harness" / "hooks" / "claude-code"
REPO = Path(__file__).resolve().parents[1]


class TestWriteBoundary:
    def test_an_undeclared_boundary_denies_nothing(self):
        """The default has to be open. Every scope that predates this field carries
        the default, so a boundary that denied by default would retroactively bound
        four experts nobody decided to bound."""
        assert WriteBoundary().denies("/anywhere/at/all.py") is None

    def test_it_returns_the_matched_pattern_not_just_a_verdict(self):
        """The guard reports which rule fired. A bare True would make a blocked
        session guess at the boundary it hit."""
        boundary = WriteBoundary(deny_globs=["*.py", "*/src/*"])
        assert boundary.denies("/home/x/thing.py") == "*.py"
        assert boundary.denies("/home/x/src/thing.rs") == "*/src/*"

    def test_matching_is_absolute_so_it_survives_a_foreign_cwd(self):
        """Experts are cross-project and `thalamus spawn --dir` runs them in other
        repositories, where nothing repo-relative resolves."""
        boundary = WriteBoundary(deny_globs=["*/src/*"])
        assert boundary.denies("/some/other/checkout/src/main.py") == "*/src/*"

    def test_a_symlink_or_dotdot_spelling_of_a_denied_file_is_denied(self, tmp_path):
        """The guard matched the string, so `.claude/skills/<name>` (a link into
        `src/`) and `<sibling>/../src/` passed a `*/src/*` deny (#424)."""
        src = tmp_path / "repo" / "src" / "pkg"
        src.mkdir(parents=True)
        (tmp_path / "repo" / "docs").mkdir()
        link = tmp_path / "repo" / "skills"
        link.symlink_to(src)
        boundary = WriteBoundary(deny_globs=["*/src/*"])
        assert boundary.denies(str(link / "SKILL.md")) == "*/src/*"
        assert boundary.denies(f"{tmp_path}/repo/docs/../src/pkg/x.py") == "*/src/*"
        assert boundary.denies(f"{tmp_path}/repo/docs/x.md") is None

    def test_an_allow_exempts_only_when_it_covers_the_file_it_resolves_to(self, tmp_path):
        """A link inside an allowed tree that points into a denied one is the same
        hole the other way round."""
        (tmp_path / "src").mkdir()
        allowed = tmp_path / "site"
        allowed.mkdir()
        (allowed / "escape").symlink_to(tmp_path / "src")
        boundary = WriteBoundary(allow_globs=["*/site/*"], deny_globs=["*/src/*", "*.py"])
        assert boundary.denies(str(allowed / "escape" / "x.py")) == "*/src/*"
        assert boundary.denies(str(allowed / "page.py")) is None

    def test_an_empty_path_is_not_a_match(self):
        """Tool payloads without a file path reach the guard; they are not writes to
        bound."""
        assert WriteBoundary(deny_globs=["*"]).denies("") is None

    def test_a_tree_scoped_deny_leaves_its_neighbours_open(self):
        """The narrow shape a role boundary usually takes. A scope that holds the
        oracle but not the fix denies the implementation tree and keeps writing the
        suite that asserts against it; a boundary that swept up its own working
        directory would block the work rather than bound the role."""
        boundary = WriteBoundary(deny_globs=["*/src/*"])
        assert boundary.denies("/r/src/thalamus/eval/oracle.py") == "*/src/*"
        assert boundary.denies("/r/tests/test_eval_oracle.py") is None

    def test_an_explicit_exception_is_narrower_than_the_language_deny(self):
        """A named tree, not a language grant — the same extension stays denied elsewhere.

        The case this exists for is a scope whose *artifact* is source code: the file
        constitutes the deliverable rather than implementing it. Widening the deny list
        would buy that by unbinding the boundary everywhere, which is the failure the
        boundary exists to prevent. An allow entry is the narrow instrument, and the
        third assertion is the one that matters — it proves the exception did not leak.
        """
        boundary = WriteBoundary(
            allow_globs=["*/artifact/*"],
            deny_globs=["*.tsx", "*.css"],
        )
        assert boundary.denies("/r/artifact/src/Film.tsx") is None
        assert boundary.denies("/r/artifact/src/film.css") is None
        assert boundary.denies("/r/src/App.tsx") == "*.tsx"


class TestRepositoryBoundary:
    """`deny_repositories`: bounded by place, so the file type stops mattering."""

    def test_a_path_inside_a_work_tree_is_denied_and_outside_is_not(self, tmp_path):
        repo = tmp_path / "repo"
        (repo / ".git").mkdir(parents=True)
        boundary = WriteBoundary(deny_repositories=True)
        assert boundary.denies(str(repo / "new" / "dir" / "app.py")) == f"git work tree {repo}"
        assert boundary.denies(str(tmp_path / "scratch" / "drive_penpot.py")) is None

    def test_a_linked_worktree_counts(self, tmp_path):
        """A linked worktree or a submodule has a `.git` file, not a directory."""
        tree = tmp_path / "wt"
        tree.mkdir()
        (tree / ".git").write_text("gitdir: /elsewhere\n")
        assert WriteBoundary(deny_repositories=True).denies(str(tree / "x.md"))

    def test_a_symlink_out_of_scratch_into_a_repo_is_denied(self, tmp_path):
        repo = tmp_path / "repo"
        (repo / ".git").mkdir(parents=True)
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        (scratch / "into").symlink_to(repo)
        assert WriteBoundary(deny_repositories=True).denies(str(scratch / "into" / "a.js"))

    def test_an_allow_still_exempts_a_tree_inside_a_repo(self, tmp_path):
        repo = tmp_path / "repo"
        (repo / ".git").mkdir(parents=True)
        boundary = WriteBoundary(deny_repositories=True, allow_globs=["*/videos/*"])
        assert boundary.denies(str(repo / "videos" / "Film.tsx")) is None
        assert boundary.denies(str(repo / "docs" / "x.md"))

    def test_the_flag_is_off_by_default(self, tmp_path):
        (tmp_path / ".git").mkdir()
        assert WriteBoundary().denies(str(tmp_path / "x.py")) is None
        assert WriteBoundary().denies_command("git commit -m x") is None

    @pytest.mark.parametrize("command,fired", [
        ("git commit -m x", "git commit"),
        ("cd /r && git add a.py", "git add"),
        ("git -C /r push origin main", "git push"),
        ("FOO=1 git -c user.name=x commit -m y", "git commit"),
        ("/usr/bin/git rebase main", "git rebase"),
        ("git diff | git apply", "git apply"),
        ("git worktree add ../x", "git worktree add"),
        ("true\ngit checkout -b feature", "git checkout"),
    ])
    def test_a_repository_changing_git_command_is_denied(self, command, fired):
        assert WriteBoundary(deny_repositories=True).denies_command(command) == fired

    @pytest.mark.parametrize("command", [
        "git status", "git log --oneline -5", "git diff HEAD~1", "git show abc:f.py",
        "git worktree list", "git -C /r branch -a", "git fetch origin",
        'echo "git commit"', "gitk commit", "x=$(git rev-parse HEAD)",
    ])
    def test_reading_a_repository_stays_open(self, command):
        """A scope bounded off repositories still has to read them."""
        assert WriteBoundary(deny_repositories=True).denies_command(command) is None


class TestShippedManifests:
    def test_designer_is_bounded_off_repositories_not_off_file_types(self, tmp_path):
        """Scripts outside a work tree are its working material; anything inside one,
        a design file included, belongs to the repository's owner."""
        boundary = load_manifest("designer").write_boundary
        assert boundary.deny_globs == []
        for name in ("app.js", "drive_penpot.py", "mock.svg", "spec.md"):
            assert boundary.denies(str(REPO / name)), f"{name} is inside a repository"
            assert boundary.denies(str(tmp_path / name)) is None, f"{name} is outside one"
        assert boundary.denies_command("git commit -m mock") == "git commit"

    def test_architect_carries_no_boundary_by_charter(self):
        """It writes the changes it proposes; a path deny would block the work rather
        than bound a role. Its boundary is the pin trigger, which is a
        weaker guarantee and is named as one."""
        assert load_manifest("architect").write_boundary.deny_globs == []

    @pytest.mark.parametrize("scope", ["literature", "eval-methodology"])
    def test_the_experts_that_predate_the_field_are_untouched(self, scope):
        assert load_manifest(scope).write_boundary.deny_globs == []

    def test_every_declared_boundary_explains_itself(self):
        """A block that cannot say why teaches route-around.

        Over every expert rather than a named subset: the manifests are operator
        files and the set of them changes, so a fixed list would stop covering the
        expert added after it was written."""
        declared = [
            scope for scope in available_scopes()
            if load_manifest(scope).write_boundary.declared
        ]
        assert declared, "no shipped manifest declares a write boundary"
        for scope in declared:
            manifest = load_manifest(scope)
            assert manifest.write_boundary.reason.strip(), f"{scope} blocks without a reason"


class TestCapabilityBoundary:
    def test_an_undeclared_boundary_inherits_the_expert_default(self):
        """The opposite of WriteBoundary's default, and the whole design rests on
        it: the operator's decision covers every expert, so silence means inherit. A
        caller reading the raw field would unbind every scope but `designer`."""
        manifest = ExpertManifest(scope="x", name="X")
        assert manifest.capability_boundary is None
        assert manifest.effective_capability_boundary is EXPERT_CAPABILITY_DEFAULT

    def test_an_explicit_empty_block_is_the_opt_out(self):
        """Three states, each with a written meaning. Without this one, a scope
        whose charter IS design has no way to say so."""
        manifest = ExpertManifest(scope="x", name="X", capability_boundary={})
        assert manifest.effective_capability_boundary.denies_tool("Artifact") is None
        assert manifest.effective_capability_boundary.denies_skill("artifact-design") is None

    def test_skills_match_by_glob_so_an_upstream_rename_still_lands(self):
        """The skill namespace is owned upstream and can be renamed or split without
        warning; equality matching would fail silently toward permitting."""
        boundary = CapabilityBoundary(deny_skills=["artifact-*", "frontend-design*"])
        assert boundary.denies_skill("artifact-design") == "artifact-*"
        assert boundary.denies_skill("artifact-design-web") == "artifact-*"
        assert boundary.denies_skill("frontend-design:frontend-design") == "frontend-design*"
        assert boundary.denies_skill("recall-strategy") is None

    def test_the_expert_default_covers_the_design_surface(self):
        """Named individually: a bundled assertion cannot say which half failed."""
        for skill in ("artifact-design", "artifact-diagramming", "artifact-capabilities",
                      "frontend-design:frontend-design", "dataviz", "author-repo-diagram"):
            assert EXPERT_CAPABILITY_DEFAULT.denies_skill(skill), f"{skill} is design work"
        assert EXPERT_CAPABILITY_DEFAULT.denies_tool("Artifact")
        assert EXPERT_CAPABILITY_DEFAULT.denies_tool("mcp__penpot__create_shape")

    def test_a_plugin_namespaced_skill_is_matched_by_its_own_name(self):
        """fnmatch anchors at the start, so `artifact-*` missed
        `anthropic-skills:artifact-emulator` (#425)."""
        assert EXPERT_CAPABILITY_DEFAULT.denies_skill(
            "anthropic-skills:artifact-emulator") == "artifact-*"
        assert EXPERT_CAPABILITY_DEFAULT.denies_skill("anthropic-skills:pdf") is None

    def test_the_artifacts_connector_publishes_nothing_and_reads_everything(self):
        """`mcp__claude-artifacts__*` publishes the pages `Artifact` does. Its reads
        are carved back out the way `Artifact`'s `list` is, and a tool the server
        adds later stays denied (#425)."""
        for tool in ("publish_version", "publish_files", "edit_version",
                     "create_from_type", "delete_artifact", "a_tool_added_next_release"):
            assert EXPERT_CAPABILITY_DEFAULT.denies_tool(f"mcp__claude-artifacts__{tool}"), tool
        for tool in ("get_artifact", "list_artifacts", "read_artifact", "read_file"):
            assert EXPERT_CAPABILITY_DEFAULT.denies_tool(f"mcp__claude-artifacts__{tool}") is None

    def test_allow_tools_carves_a_name_back_out_of_a_deny(self):
        """The read/comment grant a scope like `frontend` needs: a deny on the whole
        MCP server, with specific tool names un-blocked."""
        boundary = CapabilityBoundary(
            deny_tools=["mcp__penpot__*"],
            allow_tools=["mcp__penpot__get_comments", "mcp__penpot__create_comment"],
        )
        assert boundary.denies_tool("mcp__penpot__get_comments") is None
        assert boundary.denies_tool("mcp__penpot__create_comment") is None
        assert boundary.denies_tool("mcp__penpot__create_shape") == "mcp__penpot__*"

    def test_allow_tools_grants_nothing_on_its_own(self):
        """It narrows a deny; it is not a second, independent grant. A name in
        `allow_tools` that no `deny_tools` pattern reaches was never going to be
        denied, and one that isn't covered by any deny stays exactly as open as an
        undeclared boundary — `allow_tools` cannot deny anything by itself."""
        boundary = CapabilityBoundary(deny_tools=[], allow_tools=["mcp__penpot__get_comments"])
        assert boundary.denies_tool("mcp__penpot__get_comments") is None
        assert boundary.denies_tool("mcp__penpot__create_shape") is None

    def test_a_new_tool_in_the_denied_namespace_defaults_to_blocked(self):
        """The failure direction `allow_tools` exists to invert relative to
        `deny_skills`'s residual: a tool this list has never heard of stays denied,
        because the server it belongs to can add one after this boundary was
        written, and the scope holding it must not get it for free."""
        boundary = CapabilityBoundary(
            deny_tools=["mcp__penpot__*"],
            allow_tools=["mcp__penpot__get_comments"],
        )
        assert boundary.denies_tool("mcp__penpot__some_tool_added_next_release") == "mcp__penpot__*"

    def test_it_leaves_the_working_skills_alone(self):
        """A capability boundary that caught the skills an expert needs to do its job
        would teach route-around, which this project prices above the gap it closes."""
        for skill in ("recall-strategy", "gremlin-python", "ground-in-literature",
                      "consult-an-expert", "add-an-expert"):
            assert EXPERT_CAPABILITY_DEFAULT.denies_skill(skill) is None
        for tool in ("Read", "Write", "Bash", "Task"):
            assert EXPERT_CAPABILITY_DEFAULT.denies_tool(tool) is None

    def test_an_empty_name_is_not_a_match(self):
        """Payloads reach the guard without a skill name; they are not invocations."""
        boundary = CapabilityBoundary(deny_skills=["*"], deny_tools=["*"])
        assert boundary.denies_skill("") is None
        assert boundary.denies_tool("") is None


class TestShippedCapabilityBoundaries:
    def test_designer_is_the_one_scope_that_opts_out(self):
        boundary = load_manifest("designer").effective_capability_boundary
        assert boundary.denies_tool("Artifact") is None
        assert boundary.denies_skill("author-repo-diagram") is None

    @pytest.mark.parametrize(
        "scope", [s for s in available_scopes() if s != "designer"]
    )
    def test_every_other_pinned_scope_inherits_the_deny(self, scope):
        """Declared once, inherited everywhere — the property that makes storing it
        once safe rather than merely tidy.

        Parametrized over the experts on disk rather than over a written list, so an
        expert added tomorrow is covered without anyone remembering to add it here."""
        boundary = load_manifest(scope).effective_capability_boundary
        assert boundary.denies_skill("artifact-design")
        assert boundary.denies_tool("Artifact")

    def test_the_default_explains_itself_and_names_the_alternative(self):
        """A block that cannot say what to do instead teaches route-around."""
        reason = EXPERT_CAPABILITY_DEFAULT.reason
        assert reason.strip()
        assert "markdown" in reason.lower()


def run_guard(payload, home, env=None):
    full_env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    if env:
        full_env.update(env)
    return subprocess.run(
        [str(HOOKS / "role-guard.sh")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=full_env,
        timeout=60,
    )


def write_payload(file_path, tool_name="Write"):
    return {
        "session_id": "rg-1",
        "cwd": str(REPO),
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": {"file_path": file_path},
    }


def _mcp_tool_payload(tool_name):
    return {
        "session_id": "rg-1",
        "cwd": str(REPO),
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": {},
    }


def _experts_config(tmp_path, manifests):
    """A THALAMUS_CONFIG_DIR value carrying the given {scope: yaml_text} manifests.

    Self-contained rather than pointed at the shipped experts: `frontend`'s real
    capability_boundary lives outside this checkout (config/experts is
    THALAMUS_CONFIG_DIR-overridden to a private notes repo in the operator's own
    setup), so a test asserting the *mechanism* has to build its own fixture scope
    rather than assume that file is present.
    """
    experts = tmp_path / "config" / "experts"
    experts.mkdir(parents=True, exist_ok=True)
    for scope, text in manifests.items():
        (experts / f"{scope}.yaml").write_text(text)
    return str(tmp_path / "config")


class TestRoleGuardHook:
    def test_it_blocks_a_bounded_scope_and_says_which_rule_fired(self, tmp_path):
        result = run_guard(
            write_payload(f"{REPO}/packages/thalamus-console/src/thalamus_console/static/app.js"),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-designer"},
        )
        assert result.returncode == 2
        assert f"git work tree {REPO}" in result.stderr
        assert "config/experts/designer.yaml" in result.stderr

    def test_it_routes_the_artifacts_connector_to_the_capability_boundary(self, tmp_path):
        """The case arm sent `mcp__claude-artifacts__*` to `exit 0` before (#425)."""
        payload = {"tool_name": "mcp__claude-artifacts__publish_version",
                   "tool_input": {"content": "<!DOCTYPE html>"}, "session_id": "test",
                   "cwd": str(REPO)}
        blocked = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-architect"})
        assert blocked.returncode == 2, blocked.stderr
        payload["tool_name"] = "mcp__claude-artifacts__read_artifact"
        read = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-architect"})
        assert read.returncode == 0, read.stderr

    def test_it_passes_a_script_outside_any_repository(self, tmp_path):
        """What the repository boundary exists to permit: a designer script that
        drives the design tool, written to scratch."""
        result = run_guard(
            write_payload(str(tmp_path / "scratch" / "drive_penpot.py")),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-designer"},
        )
        assert result.returncode == 0, result.stderr

    def test_it_blocks_a_commit_from_the_shell_and_names_the_subcommand(self, tmp_path):
        """#490: a designer subagent with Edit and Write blocked committed code through
        Bash. The command half closes that route."""
        payload = {"session_id": "rg-1", "cwd": str(REPO), "tool_name": "Bash",
                   "agent_type": "general-purpose",
                   "tool_input": {"command": "git add app.py && git commit -m feature"}}
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 2, result.stderr
        assert "does not run `git add`" in result.stderr
        assert "deny_repositories" in result.stderr

    def test_a_read_only_git_command_passes(self, tmp_path):
        payload = {"session_id": "rg-1", "cwd": str(REPO), "tool_name": "Bash",
                   "tool_input": {"command": "git status --short && git log -3"}}
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 0, result.stderr

    def test_a_command_past_the_argument_limit_is_still_read(self, tmp_path):
        """The command reaches Python on a file descriptor, not in argv, where one
        string past 128 KiB would fail the exec and pass the call."""
        command = "cat > /tmp/x <<'EOF'\n" + "x" * 200_000 + "\nEOF\ngit commit -am big"
        payload = {"session_id": "rg-1", "cwd": str(REPO), "tool_name": "Bash",
                   "tool_input": {"command": command}}
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 2, result.stderr

    def test_main_reaches_no_manifest_on_an_unowned_path(self, tmp_path):
        """`main` has no manifest by design, so the short-circuit still returns before
        anything loads one — the 151ms import this exemption exists to avoid.

        It is no longer the *first* thing the guard does. An owned path is tested
        ahead of it, because ownership is the one rule that must bind `main` too, and
        that test is deliberately cheap enough to sit on the hot path
        (`contract/ownership.py`). This asserts what survives: an unowned target in a
        `main` session still reaches no manifest."""
        result = run_guard(write_payload(f"{REPO}/src/thalamus/cli.py"), tmp_path)
        assert result.returncode == 0

    def test_a_scope_with_no_boundary_is_unaffected(self, tmp_path):
        result = run_guard(
            write_payload(f"{REPO}/src/thalamus/cli.py"),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-architect"},
        )
        assert result.returncode == 0

    def test_a_subagent_is_bound_by_its_own_scope_not_its_launcher(self, tmp_path):
        """A subagent inherits its launcher's environment wholesale, so both env
        channels name whoever spawned it. Only the payload's `agent_type` names the
        agent actually running, and it wins. Measured 2026-08-11 over 1132 subagent
        tool calls: env-only resolution named the right scope 6.4% of the time."""
        payload = write_payload(f"{REPO}/packages/thalamus-console/src/thalamus_console/static/app.js")
        payload["agent_type"] = "thalamus-designer"
        result = run_guard(payload, tmp_path, {"THALAMUS_SCOPE": "main"})
        assert result.returncode == 2
        assert "git work tree" in result.stderr

    def test_a_generic_subagent_still_inherits_the_pin(self, tmp_path):
        """`Explore` and `general-purpose` name no manifest, so resolution falls
        through to the launcher's pin. Short-circuiting on any agent_type instead
        would make `Agent(subagent_type="general-purpose")` a one-line route around
        every expert's boundary."""
        payload = write_payload(f"{REPO}/packages/thalamus-console/src/thalamus_console/static/app.js")
        payload["agent_type"] = "general-purpose"
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 2

    def test_it_blocks_a_design_skill_from_a_bounded_scope(self, tmp_path):
        """The incident this boundary answers: a pinned expert reaching for the
        design skills and spending its charter on presentation."""
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "Skill",
            "tool_input": {"skill": "artifact-design"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-literature"})
        assert result.returncode == 2
        assert "artifact-*" in result.stderr

    def test_it_passes_a_design_skill_for_the_designer(self, tmp_path):
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "Skill",
            "tool_input": {"skill": "author-repo-diagram"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 0

    def test_it_passes_a_working_skill_for_a_bounded_scope(self, tmp_path):
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "Skill",
            "tool_input": {"skill": "recall-strategy"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-literature"})
        assert result.returncode == 0

    def test_it_blocks_artifact_publishing_from_a_bounded_scope(self, tmp_path):
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "Artifact",
            "tool_input": {"file_path": f"{REPO}/findings.html", "favicon": "📚"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-literature"})
        assert result.returncode == 2
        assert "Artifact" in result.stderr

    def test_listing_artifacts_stays_open(self, tmp_path):
        """Listing is read-only. A scope that may not publish may still see what
        exists, or it cannot even tell the operator what it would have written."""
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "Artifact",
            "tool_input": {"action": "list"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-literature"})
        assert result.returncode == 0

    def test_it_blocks_an_mcp_penpot_tool_from_a_scope_with_no_override(self, tmp_path):
        """A scope that declares no `capability_boundary` at all inherits
        EXPERT_CAPABILITY_DEFAULT's blanket `mcp__penpot__*` deny, the same way it
        already inherits the `Artifact` deny."""
        config = _experts_config(tmp_path, {"plain": "scope: plain\nname: Plain\n"})
        result = run_guard(
            _mcp_tool_payload("mcp__penpot__create_shape"),
            tmp_path,
            {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-plain"},
        )
        assert result.returncode == 2
        assert "mcp__penpot__*" in result.stderr

    def test_it_passes_an_mcp_penpot_tool_a_scope_explicitly_allows(self, tmp_path):
        """`frontend`'s shape: deny the whole server, allow the read/comment names
        back out."""
        manifest = (
            "scope: viewer\nname: Viewer\n"
            "capability_boundary:\n"
            "  deny_tools: [\"mcp__penpot__*\"]\n"
            "  allow_tools: [\"mcp__penpot__get_comments\", \"mcp__penpot__create_comment\"]\n"
            "  reason: view and comment only\n"
        )
        config = _experts_config(tmp_path, {"viewer": manifest})
        env = {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-viewer"}

        allowed = run_guard(_mcp_tool_payload("mcp__penpot__get_comments"), tmp_path, env)
        assert allowed.returncode == 0

        blocked = run_guard(_mcp_tool_payload("mcp__penpot__create_shape"), tmp_path, env)
        assert blocked.returncode == 2
        assert "mcp__penpot__*" in blocked.stderr

    def test_a_manifest_that_denies_bash_stops_bash(self, tmp_path):
        """A job context without a shell is a manifest copy denying `Bash`. The guard
        used to fall through to `exit 0` before reading the manifest (#428)."""
        manifest = (
            "scope: noshell\nname: No shell\n"
            "capability_boundary:\n"
            "  deny_tools: [\"Bash\"]\n"
            "  reason: this job runs no shell commands\n"
        )
        config = _experts_config(tmp_path, {"noshell": manifest, "plain": "scope: plain\nname: Plain\n"})
        bash = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "session_id": "test",
                "cwd": str(REPO)}

        blocked = run_guard(bash, tmp_path,
                            {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-noshell"})
        assert blocked.returncode == 2, blocked.stderr
        assert "Bash" in blocked.stderr

        for agent in ("thalamus-plain", ""):
            passed = run_guard(bash, tmp_path, {"THALAMUS_CONFIG_DIR": config,
                                                "CLAUDE_CODE_AGENT": agent})
            assert passed.returncode == 0, (agent, passed.stderr)

    def test_a_reason_larger_than_the_pipe_buffer_still_blocks(self, tmp_path):
        """Scenario: the manifest's `reason` is longer than a pipe will hold at once

        The guard lifts the matched pattern off the first line of the Python
        verdict. Lifting it with `printf | head -n1` is a race: `head` exits at the
        first newline and closes the pipe, the writer takes SIGPIPE, `pipefail`
        makes the substitution 141 and `errexit` kills the guard with nothing on
        stderr — the boundary does not fire and no surface says so.

        Measured 2026-09-11: ~0.4% of calls at 250 concurrent invocations, which
        reached CI as a flaky `test_an_mcp_tool_is_passed_through_untouched` in
        tests/test_codex_hooks.py. A reason past the 64 KiB pipe buffer makes the
        same failure happen every time, which is what this asserts against.
        """
        manifest = (
            "scope: wordy\nname: Wordy\n"
            "capability_boundary:\n"
            '  deny_tools: ["mcp__penpot__*"]\n'
            f'  reason: "{"why " * 30000}"\n'
        )
        config = _experts_config(tmp_path, {"wordy": manifest})
        result = run_guard(
            _mcp_tool_payload("mcp__penpot__create_shape"),
            tmp_path,
            {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-wordy"},
        )
        assert result.returncode == 2, result
        assert "mcp__penpot__*" in result.stderr

    def test_what_a_shell_command_writes_is_not_read(self, tmp_path):
        """Bash can still write into a work tree by redirection, and that miss is
        deliberate — a miss is the cheaper error than a false positive. The guard
        matches git's write subcommands and does not pretend to parse the shell."""
        payload = {"session_id": "rg-1", "cwd": str(REPO), "tool_name": "Bash",
                   "tool_input": {"command": f"echo x > {REPO}/src/x.py"}}
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 0

    def test_notebook_edits_are_bounded_under_their_own_key(self, tmp_path):
        payload = {
            "session_id": "rg-1",
            "cwd": str(REPO),
            "tool_name": "NotebookEdit",
            "tool_input": {"notebook_path": f"{REPO}/analysis.py"},
        }
        result = run_guard(payload, tmp_path, {"CLAUDE_CODE_AGENT": "thalamus-designer"})
        assert result.returncode == 2

    def test_an_unknown_scope_fails_open(self, tmp_path):
        """Defence-in-depth over a boundary the manifest also states in prose. A hook
        that hard-failed every edit because a manifest moved would be worse than an
        unenforced boundary."""
        result = run_guard(
            write_payload(f"{REPO}/src/thalamus/cli.py"),
            tmp_path,
            {"THALAMUS_SCOPE": "no-such-expert"},
        )
        assert result.returncode == 0

    def test_a_sandbox_is_not_a_session(self, tmp_path):
        """Headless distillation and ingest runs are the machinery, not sessions in
        it — every hook returns early there."""
        result = run_guard(
            write_payload(f"{REPO}/packages/thalamus-console/src/thalamus_console/static/app.js"),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-designer", "THALAMUS_SANDBOX": "1"},
        )
        assert result.returncode == 0

    def test_both_verdicts_reach_the_guard_log(self, tmp_path):
        """The granularity audit reads this log: "never came near its own boundary"
        is evidence about a scope's partition exactly as a block is."""
        run_guard(
            write_payload(f"{REPO}/packages/thalamus-console/src/thalamus_console/static/app.js"),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-designer"},
        )
        run_guard(
            write_payload(str(tmp_path / "scratch" / "wireframe.svg")),
            tmp_path,
            {"CLAUDE_CODE_AGENT": "thalamus-designer"},
        )
        rows = [
            json.loads(line)
            for path in (tmp_path / ".thalamus" / "guards").glob("*.jsonl")
            for line in path.read_text().splitlines()
        ]
        assert {row["verdict"] for row in rows} == {"block", "pass"}
        assert all(row["guard"] == "role-boundary" for row in rows)
        blocked = next(row for row in rows if row["verdict"] == "block")
        assert blocked["pattern"] == f"git work tree {REPO}"
        assert blocked["scope"] == "designer"


def test_the_guard_is_wired_into_the_installer():
    """A guard that ships uninstalled is prose with extra steps.

    The matcher is asserted per tool rather than as one string: a boundary the guard
    enforces but the installer never routes to it is exactly the silent gap this
    test exists to catch, and an equality assertion hides which tool went missing.
    """
    matchers = [m for event, m, script in HOOK_WIRING
                if (event, script) == ("PreToolUse", "role-guard.sh")]
    assert len(matchers) == 1, "the role guard should be wired exactly once"
    wired = set(matchers[0].split("|"))
    for tool in ("Edit", "Write", "NotebookEdit", "Skill", "Artifact", "Bash",
                 "mcp__penpot__.*", "mcp__claude-artifacts__.*"):
        assert tool in wired, f"{tool} is bounded by the guard but never routed to it"


def test_a_manifest_round_trips_the_boundary():
    """The field is tier-0 operator configuration; it has to survive the YAML."""
    manifest = ExpertManifest(
        scope="x", name="X", write_boundary={"deny_globs": ["*.py"], "reason": "because"}
    )
    assert manifest.write_boundary.denies("/a/b.py") == "*.py"
    assert manifest.write_boundary.reason == "because"


def test_a_manifest_round_trips_allow_tools():
    """`frontend`'s read/comment grant is declared exactly this way on disk."""
    manifest = ExpertManifest(
        scope="x",
        name="X",
        capability_boundary={
            "deny_tools": ["mcp__penpot__*"],
            "allow_tools": ["mcp__penpot__get_comments"],
            "reason": "because",
        },
    )
    boundary = manifest.effective_capability_boundary
    assert boundary.denies_tool("mcp__penpot__get_comments") is None
    assert boundary.denies_tool("mcp__penpot__create_shape") == "mcp__penpot__*"

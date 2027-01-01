"""The runner. `python tests/qe/run.py --tier fast`

Not a pytest plugin and not a `thalamus` subcommand. Both absences are deliberate:
pytest is a dev-only extra, and the suite lives outside `src/` because it must not ship
in the wheel — a released package carrying known-red entries would hand every installer
a working oracle for the defects in the release they just installed.

Exit codes are separated rather than collapsed into one red X, because if every failure
renders identically the cheap ones get rerun until green, and rerunning until green is
the (1-p)^k laundering channel wearing process clothes:

    0  every case passed, or failed exactly as triaged
    1  a NEW failure, or a known-red that DRIFTED into a different defect
    2  a case PASSED that an expectation says should fail — delete the expectation
    3  a case is MALFORMED — the check itself is broken, which is not evidence
"""

from __future__ import annotations

import argparse
import importlib
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))

from qe import expectations as exp_mod  # noqa: E402
from qe import ledger as ledger_mod  # noqa: E402
from qe.model import Case, CaseResult, Finding, Outcome, Tier, missing_substrate  # noqa: E402

REPO_ROOT = _HERE.parents[1]

# Resolved by NAME, never by holding a callable in a data file. This is what lets the
# committed expectations file name a case without importing it, and it is why an
# unresolvable name is MALFORMED rather than a silent skip — a suite that quietly drops
# a case it cannot find reports green over a shrinking denominator.
CASE_MODULES = (
    "qe.cases.ingress_floor",
    "qe.cases.cursor_store_duplicate_call_id",
    "qe.cases.cursor_store_result_name",
    "qe.cases.install_driver_gates",
    "qe.cases.hook_arming",
    "qe.cases.guard_failopen",
    "qe.cases.role_guard_path_normalization",
    "qe.cases.role_guard_capability_names",
    "qe.cases.capability_boundary_denies_bash",
    "qe.cases.ingest_gate",
    "qe.cases.floor_coverage",
    "qe.cases.ingest_redirect",
    "qe.cases.home_isolation",
    "qe.cases.tmux_socket",
    "qe.cases.ranker_dials",
    "qe.cases.served_tier_rule",
    "qe.cases.doc_mcp_snippet",
    "qe.cases.secret_scan_heard",
    "qe.cases.prompt_template_roundtrip",
    "qe.cases.probe_vocabulary",
    "qe.cases.shadowed_tests",
    "qe.cases.session_end_hook_detachment",
    "qe.cases.session_end_shell_quote_injection",
    "qe.cases.dispatch_addressability",
    "qe.cases.tool_write_freedom",
    "qe.cases.emptiness_predicate",
    "qe.cases.console_send_oversize_text",
    "qe.cases.console_send_enter_read_as_paste",
    "qe.cases.console_attach_shared_buffer",
    "qe.cases.console_checkout_root_enclosing_repo",
    "qe.cases.arch_extractor",
    "qe.cases.arch_route_channel",
    "qe.cases.expectation_additions",
    "qe.cases.install_consent",
    "qe.cases.install_consent_scoping",
    "qe.cases.uninstall_roundtrip",
    "qe.cases.uninstall_subagent_model_residue",
    "qe.cases.uninstall_spares_hand_written_agents",
    "qe.cases.suite_containment",
    "qe.cases.published_config",
    "qe.cases.published_host_addresses",
    "qe.cases.oracle_parses_whole",
    "qe.cases.skill_arming",
    "qe.cases.reduction_binds_real_type",
    "qe.cases.longlived_caller_names_its_room",
    "qe.cases.console_write_origin",
    "qe.cases.console_rebinding_read_no_check",
    "qe.cases.console_rebinding_write_host_equals_origin",
    "qe.cases.console_host_gate_hostile_shapes",
    "qe.cases.console_host_gate_ambiguous_host",
    "qe.cases.bootstrap_list_crash",
    "qe.cases.pin_room_from_env",
    "qe.cases.confined_scope_spawn",
    "qe.cases.confined_socket_routes",
    "qe.cases.extraction_hash_value_dropped",
    "qe.cases.extraction_empty_answer",
    "qe.cases.digest_phantom_elision",
    "qe.cases.console_ledger_utf8_split",
    "qe.cases.console_read_earlier_items",
    "qe.cases.console_shorten_inner_cwd",
    "qe.cases.console_feed_odd_record_loses_tail",
    "qe.cases.console_monitor_event_line_breaks",
    "qe.cases.console_send_bool_index",
    "qe.cases.console_send_failure_silent",
    "qe.cases.console_close_reads_pane_death",
    "qe.cases.console_cache_clock_background",
    "qe.cases.console_send_text_is_data_not_argv",
    "qe.cases.console_distill_seed_clock_skew",
    "qe.cases.console_post_survives_malformed_body",
    "qe.cases.thread_approve_idempotency",
    "qe.cases.ceremony_start_race",
    "qe.cases.ceremony_index_ordering",
    "qe.cases.ledger_crash_recovery",
    "qe.cases.policy_load_collision",
    "qe.cases.worktree_artifact_identity",
    "qe.cases.artifact_projection_foreign_checkout",
    "qe.cases.init_check_pending_collapse",
    "qe.cases.subagent_scope_leak",
    "qe.cases.trace_scope_collapse",
    "qe.cases.arch_refs_ground_truth",
    "qe.cases.arch_refs_outside_tree",
    "qe.cases.mcp_tool_arg_sweep",
    "qe.cases.query_guard_evasion",
    "qe.cases.query_names_its_language",
    "qe.cases.query_render_nonstring_keys",
    "qe.cases.console_teardown_kills_reused_window",
    "qe.cases.install_cell_ceiling",
    "qe.cases.case_logic_erosion",
    "qe.cases.reflex_envelope_voice",
    "qe.cases.reflex_budget_ceiling",
    "qe.cases.reflex_dedup_key_stability",
    "qe.cases.reflex_recall_scope_isolation",
    "qe.cases.graph_guard_scope_boundary",
    "qe.cases.reflex_candidate_cap_overrun",
    "qe.cases.manifest_tier_ignored",
    "qe.cases.reflex_carrier_single_posttooluse_group",
    "qe.cases.manifest_unknown_key",
    "qe.cases.manifest_unusable_file",
    "qe.cases.write_guard_ledger",
    "qe.cases.codex_filechange_touches",
    "qe.cases.codex_trace_envelope",
    "qe.cases.codex_scope_not_forwarded",
    "qe.cases.codex_profile_without_registration",
    "qe.cases.codex_profile_bare_toml_keys",
    "qe.cases.session_end_log_per_session",
    "qe.cases.dispatch_confirmation",
    "qe.cases.graph_guard_script_pairing",
    "qe.cases.project_override_recall_key",
    "qe.cases.preflight_hook",
    "qe.cases.preflight_capability_only_guard",
    "qe.cases.preflight_guard_any_wiring",
    "qe.cases.preflight_hook_command_env",
    "qe.cases.console_spec_arming",
    "qe.cases.console_integ_roster",
    "qe.cases.console_integ_spawn_roundtrip",
    "qe.cases.console_integ_policy_writes",
    "qe.cases.console_integ_dispatch_room",
    "qe.cases.console_integ_plugins",
    "qe.cases.console_integ_origin_gate",
    "qe.cases.console_integ_source_proxy",
    "qe.cases.console_integ_source_app_sandbox",
    "qe.cases.console_not_sent_after_retry",
    "qe.cases.console_api_post_fuzz",
    "qe.cases.console_api_get_fuzz",
    "qe.cases.console_api_favorites_model",
    "qe.cases.console_api_send_is_data",
    "qe.cases.console_api_send_control_bytes",
    "qe.cases.console_api_source_proxy_fuzz",
    "qe.cases.console_browser_roster",
    "qe.cases.console_browser_composer",
    "qe.cases.console_browser_spawn",
    "qe.cases.console_browser_hygiene",
    "qe.cases.console_browser_xss",
    "qe.cases.console_browser_dead_source",
    "qe.cases.console_browser_app_isolation",
    "qe.cases.console_browser_app_write",
    "qe.cases.console_browser_repos",
    "qe.cases.console_browser_hidden",
    "qe.cases.console_browser_read_continuity",
    "qe.cases.console_browser_layout",
    "qe.cases.console_browser_overlay_keys",
    "qe.cases.console_browser_media_fold",
    "qe.cases.app_surface",
    "qe.cases.app_sessions_source",
    "qe.cases.app_sessions_frame",
    "qe.cases.console_browser_app_session_grant",
    "qe.cases.console_browser_app_token",
    "qe.cases.guard_non_object_payload",
    "qe.cases.trace_offsetless_ts",
    "qe.cases.console_service_restart_exit_unread",
)


def load_cases() -> tuple[list[Case], list[str]]:
    cases, broken = [], []
    for name in CASE_MODULES:
        try:
            module = importlib.import_module(name)
            # A module carries one `CASE`, or a `CASES` tuple when its cases share a driver.
            declared = tuple(getattr(module, "CASES", None) or (module.CASE,))
        except Exception as exc:  # noqa: BLE001
            broken.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        for case in declared:
            if not isinstance(case, Case):
                broken.append(f"{name}: CASE is {type(case).__name__}, not Case")
                continue
            cases.append(case)
    return cases, broken


def execute(case: Case) -> CaseResult:
    missing = missing_substrate(case)
    if missing:
        return CaseResult(case.name, Outcome.SKIPPED, case.tier, missing=missing)

    started = time.monotonic()
    try:
        finding = case.run()
    except Exception as exc:  # noqa: BLE001
        return CaseResult(
            case.name, Outcome.MALFORMED, case.tier,
            detail=f"{type(exc).__name__}: {exc}",
            duration_s=time.monotonic() - started,
        )
    elapsed = time.monotonic() - started

    if finding is None:
        return CaseResult(case.name, Outcome.PASSED, case.tier, duration_s=elapsed)

    if not isinstance(finding, Finding):
        return CaseResult(
            case.name, Outcome.MALFORMED, case.tier,
            detail=f"run() returned {type(finding).__name__}, expected Finding or None",
            duration_s=elapsed,
        )

    # A case emitting a class outside its own declaration is MALFORMED, not failed: an
    # expectation triaged against this case could not have anticipated the class, so
    # reconciliation would be meaningless.
    if finding.failure_class not in case.classes:
        return CaseResult(
            case.name, Outcome.MALFORMED, case.tier,
            detail=(f"emitted {finding.failure_class.value}, which is not in this case's "
                    f"declared classes {[c.value for c in case.classes]}"),
            duration_s=elapsed,
        )

    return CaseResult(case.name, Outcome.FAILED, case.tier, finding=finding, duration_s=elapsed)


_MARK = {
    exp_mod.OK: "✓", exp_mod.KNOWN_RED: "○", exp_mod.NEW_FAILURE: "✗",
    exp_mod.DRIFTED: "✗", exp_mod.FIXED: "△", exp_mod.SKIPPED: "–",
    exp_mod.MALFORMED: "!",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Thalamus adversarial suite (scope qe)")
    parser.add_argument("--tier", choices=[t.value for t in Tier], default=Tier.FAST.value)
    parser.add_argument("--all-tiers", action="store_true", help="run every tier")
    parser.add_argument("--no-ledger", action="store_true", help="do not append a run row")
    parser.add_argument(
        "--only", action="append", default=[], metavar="CASE",
        help="run exactly these cases by name, overriding --tier/--all-tiers "
             "(repeatable). Every case is still loaded, so orphan-expectation and "
             "mistagging checks still see the full set",
    )
    parser.add_argument(
        "--exclude", action="append", default=[], metavar="CASE",
        help="drop a case by name from the --tier/--all-tiers selection (repeatable). "
             "Ignored when --only is given",
    )
    args = parser.parse_args(argv)

    cases, broken = load_cases()
    known_names = {c.name for c in cases}
    unknown = sorted((set(args.only) | set(args.exclude)) - known_names)
    if unknown:
        # A misspelled or renamed case here is the same hazard as an orphan expectation
        # below: a selection flag that silently matches nothing would run a shrunken
        # suite that still reports clean. Loud and MALFORMED, before anything executes.
        for name in unknown:
            print(f"  ! {name} [{exp_mod.MALFORMED}]\n      named in --only/--exclude "
                  f"but is not a known case name")
        return 3

    if args.only:
        selected = [c for c in cases if c.name in set(args.only)]
    elif args.all_tiers:
        selected = cases
    else:
        selected = [c for c in cases if c.tier.value == args.tier]
        if args.exclude:
            selected = [c for c in selected if c.name not in set(args.exclude)]

    try:
        expectations, exp_sha = exp_mod.load()
    except exp_mod.MalformedExpectations as exc:
        # Exit 3, the code for a broken check. An unreadable oracle is not a verdict
        # about the code, and continuing on a silently shortened acknowledgement list is
        # the failure this whole file exists to prevent.
        print(f"  ! <expectations> [{exp_mod.MALFORMED}]\n      {exc}")
        return 3
    if args.only:
        tier_label = "only:" + ",".join(sorted(args.only))
    elif args.all_tiers:
        tier_label = "all"
    else:
        tier_label = args.tier
    header = ledger_mod.new_header(
        tier=tier_label,
        rev=ledger_mod.repo_rev(REPO_ROOT),
        tree_dirty=ledger_mod.dirty(REPO_ROOT),
        expectations_sha=exp_sha,
    )

    print(f"qe suite — tier={header.tier} rev={header.rev}"
          f"{' (dirty)' if header.dirty else ''} expectations={exp_sha}\n")

    rows: list[tuple[CaseResult, str]] = []
    for case in selected:
        result = execute(case)
        verdict, why = exp_mod.reconcile(result, expectations)
        rows.append((result, verdict))
        detail = result.finding.summary if result.finding else (result.detail or why)
        # The issue is printed beside the verdict, so a reader of a red run can tell a
        # reproduced-and-filed defect from a new one without opening the case.
        tag = f" (#{case.issue}{', fixed' if case.fixed else ''})" if case.issue else ""
        print(f"  {_MARK.get(verdict, '?')} {case.name}{tag} [{verdict}]")
        if detail:
            print(f"      {detail}")
        if result.finding and result.finding.witness:
            print(f"      witness: {result.finding.witness}")
        if verdict in (exp_mod.NEW_FAILURE, exp_mod.DRIFTED, exp_mod.FIXED) and why:
            print(f"      {why}")

    for entry in broken:
        print(f"  ! <unloadable> [{exp_mod.MALFORMED}]\n      {entry}")

    # An expectation naming a case that does not exist is dead config, and left
    # unreported it is this repo's signature defect committed by its own detector:
    # "case absent" and "case passed" both produce no verdict, so a stale entry for a
    # renamed or deleted case survives indefinitely while appearing to hold. Found by
    # deliberately falsifying the reconciliation mechanism rather than by reading it.
    known = {c.name for c in cases}
    orphans = sorted(set(expectations) - known)
    for name in orphans:
        print(f"  ! {name} [{exp_mod.MALFORMED}]\n      expectation names a case that does "
              f"not exist — rename or delete it; it is currently acknowledging nothing")

    # A tag that cannot be checked is a comment. `fixed` withdraws the absolution an
    # issue number grants, so the two states it must never be in are: fixed with no
    # issue to withdraw, and fixed while an expectation still acknowledges a red here.
    # The second is the one that matters — an acknowledged red on a closed defect is a
    # regression nobody reads, which is the failure `install/lint.py` guards on its own
    # side of the tree.
    mistagged = []
    for case in cases:
        if case.fixed and not case.issue:
            mistagged.append(f"{case.name}: marked fixed but names no issue — `fixed` "
                             f"withdraws what an issue number grants, and there is "
                             f"nothing here to withdraw")
        if case.fixed and case.name in expectations:
            mistagged.append(f"{case.name}: names issue #{case.issue} as fixed while an "
                             f"expectation still acknowledges its failure — the defect "
                             f"is both closed and triaged as open; delete the entry")
    for entry in mistagged:
        print(f"  ! <tagging> [{exp_mod.MALFORMED}]\n      {entry}")

    counts = ledger_mod.summarize(rows)
    print("\n" + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if broken:
        print(f"unloadable={len(broken)}")
    if orphans:
        print(f"orphan-expectations={len(orphans)}")
    if mistagged:
        print(f"mistagged-cases={len(mistagged)}")

    if not args.no_ledger and rows:
        path = ledger_mod.append(header, rows)
        print(f"ledger: {path}")

    verdicts = {v for _, v in rows}
    if broken or orphans or mistagged or exp_mod.MALFORMED in verdicts:
        print("\nA case is broken. That is not evidence about the code under test.",
              file=sys.stderr)
        return 3
    if exp_mod.NEW_FAILURE in verdicts or exp_mod.DRIFTED in verdicts:
        print("\nA new or changed failure. Triage it before acknowledging it.",
              file=sys.stderr)
        return 1
    if exp_mod.FIXED in verdicts:
        print("\nA triaged defect now passes. Delete its expectation in the same change "
              "that fixed it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

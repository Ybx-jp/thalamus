---
id: A0354-a-systemd-launched-session-distills-only-under-killmode-process
kind: claim
stated: 2026-12-20T14:34:20-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: ccd763d330edddbac2f7211ad5e1713d9a7fb424db86f16336b8e1387bc58849
---

## Assertion

A Claude Code session started inside a systemd unit is distilled only when that unit sets KillMode=process: the distillation SessionEnd starts in the background stays in the unit's control group, and under the default KillMode=control-group it is killed when the unit stops.

## Scope

metric: whether the `thalamus extract` that the Claude Code SessionEnd hook starts outlives the unit its session ran in
cohort: sessions whose `claude` process is a systemd unit's main process or a descendant of it — `systemd-run`, a service, a timer's service
condition: systemd 255; a unit that stops while the distillation is still running, which is every short headless run, since extraction takes minutes and a `claude -p` exits when it has answered

## Grounds

- code: src/thalamus/harness/hooks/claude-code/session-end.sh § "cli" =sha256:71ef3eafade91b320e8bf6ba31eb460a620b43038f2296e2aa1644210bda0339
- source: systemd-kill-killmode · §KillMode=

## Warrant

The hook backgrounds the extraction with `nohup sh -c … &` and nothing else: no `setsid`, no `systemd-run`, nothing that moves the child out of the control group it was forked in, so the child stays in the unit's group. systemd's KillMode=control-group kills every process remaining in that group when the unit stops, and it is the default; KillMode=process kills only the main process and leaves the extraction running. The log then stops after the hook's first `distilling session` line, which the console reads as a run still in progress until its stall clock expires.

## Backing

- source: systemd-kill-killmode · §KillMode=
  speaker: systemd
  quote: "If set to control-group, all remaining processes in the control group of this unit will be killed on unit stop" […]
- source: systemd-kill-killmode · §KillMode=
  speaker: systemd
  quote: "If set to process, only the main process itself is killed" […]
- source: systemd-kill-killmode · §KillMode=
  speaker: systemd
  quote: "Defaults to control-group."

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- src/thalamus/harness/hooks/claude-code/session-end.sh · standing · cites-as-live
- docs/getting-started.md · standing · cites-as-live

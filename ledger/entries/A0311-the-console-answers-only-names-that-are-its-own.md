---
id: A0311-the-console-answers-only-names-that-are-its-own
kind: claim
stated: 2026-12-04T03:24:55-08:00
author: architect
grade: argued
supersedes: A0310-allow-host-refuses-a-request-addressed-to-an-unlisted-host
verbatim_change: the predecessor said the check is off until --allow-host is given; it is now on by default, answering IP addresses, localhost and the machine's Tailscale name, with --allow-host adding names and * answering every host
verbatim_sha: a0b1558db66390f0d2d15e77ddb0741f5cf85be70727d6292fef49ab4956226f
---

## Assertion

Without a flag, the console answers a request whose Host is an IP address, localhost, a name under .localhost, or this machine's Tailscale name as the local tailscale reports it, and answers a request addressed to any other name with 403 before any route runs, a GET as well as a POST. Each --allow-host name is answered as well, and --allow-host * answers every host.

## Scope

metric: whether a request addressed to a name that is not the console's own reaches a console route
cohort: every GET and POST the console's Handler receives
condition: the check reads Host only; it is the DNS-rebinding defence, not authentication

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "host_allowed" =sha256:7aafd77740aeea2fc80da46fd7b02ad8c8ca822ae066cefe075544afe1bdb94a
- code: tests/test_console.py § "test_by_default_only_unrebindable_names_and_the_tailnet_name_are_answered" =sha256:e7d40689f1360e0b1a2bf58fbb0d24573919fdb98dc6c8bd410166ca7f919938
- code: tests/test_console.py § "test_a_rebound_read_is_refused_before_any_route_runs" =sha256:36a356154deddd334f19619092b734f7b27698c6dcbfff2e00957932daea98fd
- code: tests/test_console.py § "test_a_rebound_write_is_refused_although_origin_matches_host" =sha256:9590dabed4a12b8e1d1ab4135fd1274c1eb7b576ed7645fddedf3c37e48ce956

## Warrant

host_allowed returns True for a * entry, an IP literal, localhost or a .localhost name, the Tailscale name it is passed, or a listed name, and False otherwise, including for an absent Host. Handler.do_GET and Handler.do_POST call it before routing, passing the name TailnetName looks up with tailscale status --json; a section ground cannot pin a method, so the tests pin it over real HTTP: with no flag a GET of /api/panes addressed to an unknown host answers 403 and tmux records no capture-pane while the same read addressed to the Tailscale name is answered, and a POST to /api/send addressed to an unknown host answers 403 with no send-keys while one addressed to a listed host is answered.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-14T15:13:35-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "host_allowed" =sha256:7aafd77740aeea2fc80da46fd7b02ad8c8ca822ae066cefe075544afe1bdb94a
  artifact: sha256:1b82191d473db224d2d2eb86233630152293d597e93fc27850c04bf78bd2e87f
  note: propagated from a moved ground

- 2026-12-14T15:16:00-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "host_allowed" =sha256:1b82191d473db224d2d2eb86233630152293d597e93fc27850c04bf78bd2e87f
  note: host_allowed now refuses a Host value that is not uri-host [":" port] (userinfo, a path, a query, spaces) before parsing it, and strips the field's optional whitespace (#532). Every name the assertion says is answered still is, and every other name is still refused with 403; the change only refuses more malformed values.

## References

- docs/console.md · standing · cites-as-live

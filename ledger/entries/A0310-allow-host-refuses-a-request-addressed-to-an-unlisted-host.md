---
id: A0310-allow-host-refuses-a-request-addressed-to-an-unlisted-host
kind: claim
stated: 2026-12-04T02:43:10-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: f9519d38c927f1c751cae5732f33c0dbb02c7cefb394ed17ef0b6d5d3c181066
---

## Assertion

Once the console is given any --allow-host name, a request whose Host names a host outside that list is refused with 403 before any route runs, a GET as well as a POST, unless the Host is an IP address, localhost or a name under .localhost; with no --allow-host every host is answered.

## Scope

metric: whether a request addressed to an unlisted hostname reaches a console route
cohort: every GET and POST the console's Handler receives
condition: the check reads Host only; it is the DNS-rebinding defence, not authentication, and it is off until --allow-host is given

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "host_allowed" =sha256:c4409a5dcb4b87f788c74e70c871963734128c89a2cc2a463550f45dcd8d96fc
- code: tests/test_console.py § "test_a_rebound_read_is_refused_before_any_route_runs" =sha256:8af7ec25c07bb9801393e2c310965087106060009136fa75f8010a88d097f57c
- code: tests/test_console.py § "test_a_rebound_write_is_refused_although_origin_matches_host" =sha256:3f335c9eecc25f073d17660dc90041679c280eb28d9bd1efd9485f4876d27ef2
- code: tests/test_console.py § "test_with_no_allow_host_every_host_is_answered_as_before" =sha256:096d957e58ba64c5175d34f5a1b501235f46474991d95ffe3e12e7b06388bdae

## Warrant

host_allowed returns True for an empty list, for an IP literal and for localhost or a .localhost name, and otherwise only for a hostname in the list. Handler.do_GET and Handler.do_POST call it before routing; a section ground cannot pin a method, so the two tests pin that over real HTTP: a GET of /api/panes and a POST to /api/send addressed to an unlisted host both answer 403 and the fake tmux records no capture-pane or send-keys, while the same requests addressed to the listed host are answered. The third test pins the default.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-04T03:25:00-08:00 · superseded · grade: argued · author: architect
  evidence: entry: A0311-the-console-answers-only-names-that-are-its-own · supersedes
  note: the host check is now on by default and answers the machine's Tailscale name without a flag; host_allowed and the request gates in do_GET and do_POST are otherwise unchanged

## References

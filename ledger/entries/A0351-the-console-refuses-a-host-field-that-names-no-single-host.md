---
id: A0351-the-console-refuses-a-host-field-that-names-no-single-host
kind: claim
stated: 2026-12-14T15:16:42-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 653ee479bcdb42e38b5853d4dbb05f828d7d55767795748a7326f2160ee8d68e
---

## Assertion

Unless --allow-host * is set, the console refuses with the gate's 403 a request carrying more than one Host line, and a request whose Host value, once its optional whitespace is stripped, is not uri-host with an optional port: a value carrying userinfo, a path, a query or a space is refused rather than read as the host it ends in.

## Scope

metric: whether a Host field that names no single host reaches a console route
cohort: every GET and POST the console's Handler receives
condition: the shape check runs before any name is matched; --allow-host * disables the gate entirely

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "host_allowed" =sha256:1b82191d473db224d2d2eb86233630152293d597e93fc27850c04bf78bd2e87f
- code: tests/test_console.py § "test_a_second_host_line_is_refused_whichever_comes_first" =sha256:7af10486bcedb4aec5354181e254d61e29748a9941013375f215251a50ac4a16
- code: tests/test_console.py § "test_a_star_answers_a_request_with_two_host_lines" =sha256:540101daa465a1578e5c85a07151b24b1496b927e04e411e4fbdd49e3a04c03f

## Warrant

host_allowed strips spaces and tabs from the value and returns False for one that does not fully match _HOST_FIELD, an IP literal in brackets or a reg-name followed by an optional port, before parsing it with urlsplit, which would otherwise drop userinfo and a path. Handler._host_ok refuses a request with more than one Host line unless * is listed; a section ground cannot pin a method, so the tests pin it over real HTTP: with --allow-host naming one proxy, a GET of /api/panes carrying two Host lines answers 403 whichever line names the proxy, and tmux records no capture-pane, while one line naming the proxy is answered; with * the two-line request is answered.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live

---
id: A0304-a-confined-scope-spawns-only-through-its-broker
kind: claim
stated: 2026-12-02T12:10:08-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 8012f03356767cfb357a39051355b54b9eca5aa50d80b7f92bf8940ac534e0a1
---

## Assertion

A confined command of a scope whose manifest declares spawn access opens a session window only through a broker started for that command outside its confinement: the broker refuses a caller without the command's token, runs the ordinary spawn only for a scope matching a granted pattern that has a manifest, in an existing directory, in the roster tmux session, with a launchable harness and a plain room name, and accepts no field for a kickoff, a command, an environment or a tmux argument.

## Scope

metric: which spawn requests from a confined command reach the ordinary spawn path
cohort: scopes whose manifest declares spawn together with write_boundary.write_roots
condition: the window it opens runs under the spawned scope's own boundary, so a granted pattern of every scope lets the confined command start a session with that scope's reach

## Grounds

- code: src/thalamus/harness/spawn_broker.py § "decide" =sha256:25dd0015dceaada2dad8d2206f26d8f77f34a779ee57485eb7dca2e4040a19b3
- code: src/thalamus/harness/spawn_broker.py § "handle" =sha256:b53200d04a064cfff1ecf7a87a2706f9fef8eee4ac23616c949b5b10d164c6e3
- code: src/thalamus/harness/spawn_broker.py § "argv_for" =sha256:e7973f5e4331b186f4f31ed6f4fdf8d4dc4f8cffd826aee90a0f516d8251c36c
- code: src/thalamus/harness/confine.py § "open_spawn_broker" =sha256:cde49f8266a4fa275849f6b444809fb07c6ad024917536e2f3a43a4b40f9ba06
- code: tests/test_spawn_broker.py § "test_refuses_everything_else" =sha256:046174ef85b52b34e26a4726cccdb79f956bf3bf1b61776e516b079031c47a37

## Warrant

confine starts the broker before applying Landlock and the Unix-socket refusal and puts its loopback address and random token in THALAMUS_SPAWN_BROKER; handle refuses a request without the token, asks decide, which checks the action, the field names, the scope against the manifest patterns and the existing scopes, the directory, the session, the room and the harness, and then runs argv_for, in which each field is one argument of the ordinary spawn command. test_refuses_everything_else asserts a refusal for each field outside its allowed values, an unknown field such as a kickoff, and another action.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/concepts.md · standing · cites-as-live

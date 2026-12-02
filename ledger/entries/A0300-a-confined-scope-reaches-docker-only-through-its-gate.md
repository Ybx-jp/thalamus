---
id: A0300-a-confined-scope-reaches-docker-only-through-its-gate
kind: claim
stated: 2026-12-02T00:45:04-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: dd7d269a8889812169e3ebe5b67b870272e5dd57fc7a138154a895eba0d14be5
---

## Assertion

A confined command of a scope whose manifest declares docker access reaches the Docker daemon only through a gate started for that command outside its confinement: the gate refuses a caller without the command's token, forwards a call only when its action is among the granted ones and the container it names, resolved by the daemon, matches a granted pattern, forwards no call outside list, inspect, logs, top, stats, exec, restart, start, stop and kill, and forwards nothing behind the first request on a connection.

## Scope

metric: which Docker API calls from a confined command reach the daemon
cohort: scopes whose manifest declares docker together with write_boundary.write_roots
condition: an exec runs with the container's own access to the host; a container that bind-mounts a writable host path carries writes outside the roots

## Grounds

- code: src/thalamus/harness/docker_gate.py § "decide" =sha256:49aae40f016e94c9d3690149dc97d89be753e6afe550108578ea7ca8128bdef0
- code: src/thalamus/harness/docker_gate.py § "handle" =sha256:74897e87d093c13d220850871ad696ba4eb87d2715916c59491be702fca576c6
- code: src/thalamus/harness/docker_gate.py § "_ROUTES" =sha256:c6cd85950f0879522a122ce6a9449749c5430659d1fe6f4c75f98cc83ee32905
- code: src/thalamus/harness/confine.py § "confine" =sha256:d1e915560416dfa8f48e39f0504156eb642562ab392f427120c299cbd78fc837
- code: tests/test_docker_gate.py § "TestGate" =sha256:c8c400d9f2836926120d48806ea9ac62b380096383df4966b789ad79f68412e3
- search: corpus=src/thalamus/harness/docker_gate.py; query="upstream.sendall"; date=2026-12-02

## Warrant

confine starts the gate before applying Landlock and the Unix-socket refusal, and the command's DOCKER_HOST names its loopback port with a random token as the first path segment; handle refuses a request whose path lacks the token or that carries a chunked body, asks decide, which routes the call by _ROUTES and resolves the container through the daemon, and forwards exactly the declared body with Connection: close. TestGate asserts against a stand-in daemon that records what reaches it: granted calls arrive, a container outside the patterns, an ungranted action, an unrouted call and a tokenless caller arrive nowhere, and a request pipelined behind a granted one does not arrive, a case that fails when the body is not cut at its declared length. A search of the gate for where it writes to the daemon finds the one send in handle, after decide.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T12:11:04-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:d1e915560416dfa8f48e39f0504156eb642562ab392f427120c299cbd78fc837
  artifact: sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
  note: propagated from a moved ground

- 2026-12-02T12:20:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
  note: confine starts the spawn broker after the docker gate; the gate is started the same way and docker_gate.start now forks through the shared fork_server, so the assertion is unaffected

## References

- docs/concepts.md · standing · cites-as-live

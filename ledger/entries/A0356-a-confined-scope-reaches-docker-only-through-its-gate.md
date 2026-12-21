---
id: A0356-a-confined-scope-reaches-docker-only-through-its-gate
kind: claim
stated: 2026-12-20T16:29:06-08:00
author: cl-master
grade: measured
supersedes: A0300-a-confined-scope-reaches-docker-only-through-its-gate
verbatim_change: the Assertion is unchanged; the Scope adds a Unix socket descriptor to the daemon that the command inherits as unbounded
verbatim_sha: f6cf67816244ce49d011d72dc0170af78783030b1d28b40ae16bbfb4b27ec658
---

## Assertion

A confined command of a scope whose manifest declares docker access reaches the Docker daemon only through a gate started for that command outside its confinement: the gate refuses a caller without the command's token, forwards a call only when its action is among the granted ones and the container it names, resolved by the daemon, matches a granted pattern, forwards no call outside list, inspect, logs, top, stats, exec, restart, start, stop and kill, and forwards nothing behind the first request on a connection.

## Scope

metric: which Docker API calls from a confined command reach the daemon
cohort: scopes whose manifest declares docker together with write_boundary.write_roots
condition: an exec runs with the container's own access to the host; a container that bind-mounts a writable host path carries writes outside the roots; a Unix socket descriptor to the daemon that the command inherits is not bounded

## Grounds

- code: src/thalamus/harness/docker_gate.py § "decide" =sha256:49aae40f016e94c9d3690149dc97d89be753e6afe550108578ea7ca8128bdef0
- code: src/thalamus/harness/docker_gate.py § "handle" =sha256:74897e87d093c13d220850871ad696ba4eb87d2715916c59491be702fca576c6
- code: src/thalamus/harness/docker_gate.py § "_ROUTES" =sha256:c6cd85950f0879522a122ce6a9449749c5430659d1fe6f4c75f98cc83ee32905
- code: src/thalamus/harness/confine.py § "confine" =sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
- code: tests/test_docker_gate.py § "TestGate" =sha256:c8c400d9f2836926120d48806ea9ac62b380096383df4966b789ad79f68412e3
- search: corpus=src/thalamus/harness/docker_gate.py; query="upstream.sendall"; date=2026-12-20
- entry: A0355-confined-commands-write-only-beneath-their-roots · cites-as-live

## Warrant

The only half rests on A0355: a confined command cannot open a Unix stream socket by the socket call, by io_uring or through another architecture's entry, so the daemon's own socket is out of its reach and the gate's loopback port is the one way in. confine starts the gate before applying Landlock and the Unix-socket refusal, and the command's DOCKER_HOST names its loopback port with a random token as the first path segment; handle refuses a request whose path lacks the token or that carries a chunked body, asks decide, which routes the call by _ROUTES and resolves the container through the daemon, and forwards exactly the declared body with Connection: close. TestGate asserts against a stand-in daemon that records what reaches it: granted calls arrive, a container outside the patterns, an ungranted action, an unrouted call and a tokenless caller arrive nowhere, and a request pipelined behind a granted one does not arrive, a case that fails when the body is not cut at its declared length. A search of the gate for where it writes to the daemon finds the one send in handle, after decide.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live

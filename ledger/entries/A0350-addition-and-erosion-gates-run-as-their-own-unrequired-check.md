---
id: A0350-addition-and-erosion-gates-run-as-their-own-unrequired-check
kind: claim
stated: 2026-12-13T15:58:35-08:00
author: cl-master
grade: argued
supersedes: A0206-addition-gate-runs-as-its-own-unrequired-check
verbatim_change: case-erosion-is-never-silent moves from adversarial to mute-review beside expectation-additions-are-never-silent; mute-review now runs two cases, adversarial every other fast-tier case
verbatim_sha: 98e12c01d7a236ea4078b241a749d733d8fe21291c42c8d8c94b9dd010dd9fc6
---

## Assertion

In CI the adversarial job runs every fast-tier qe case except expectation-additions-are-never-silent and case-erosion-is-never-silent, and those two run alone in a separate mute-review job, so the red either case raises on a pull request (an added known-red entry, or a removed case, Finding( site or classes= member) shows as a red mute-review and never as a red adversarial.

## Scope

metric: which CI job reports the additions case's and the erosion case's verdicts
cohort: the qe-fast workflow's jobs on push and pull_request
condition: which checks block a merge is set by the repository ruleset, not by this tree; on 2026-12-13 the master ruleset required verify, adversarial, install-cell and install-matrix, and not mute-review

## Grounds

- yaml: .github/workflows/qe-fast.yml § "jobs" =sha256:3309b6e41465887abfbb23079451605187975a51218ea3053b2f31845812bd73

## Warrant

The jobs table defines adversarial with run.py --tier fast --exclude expectation-additions-are-never-silent --exclude case-erosion-is-never-silent and mute-review with run.py --only expectation-additions-are-never-silent --only case-erosion-is-never-silent, so each of the two cases is selected by exactly one of the two jobs, and every other fast-tier case by adversarial alone.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- CLAUDE.md · standing · cites-as-live

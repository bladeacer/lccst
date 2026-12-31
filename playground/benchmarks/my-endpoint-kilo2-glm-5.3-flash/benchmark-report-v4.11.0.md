# LCCST Playground Benchmark Report

**Provider:** my-endpoint
**Harness:** kilo2
**Harness Version:** kilo2 v0.0.0-v2-393 (~/.local/share/pnpm/bin/kilo2)
**Model:** glm-5.3-flash
**Requested Model ID:** my-endpoint/glm-5.3-flash
**Agent Tag:** my-endpoint-kilo2-glm-5.3-flash
**Active Ecosystem MCPs:** lccst-telemetry
**Skill Protocol Engine:** v4.11.0
**jh Skill Version:** v0.9.4
**Python Runtime:** 3.13.11 | **pnpm:** 12.29.0 | **Go:** 1.27.5-X:nodwarf5

> **Four variants.** A run measures `plain`, `jh`, `lccst`, and `jh-lccst`. The score table compares `plain` with `jh + lccst`. The overview lists all four without a score.
> **Model verified.** The host store recorded `my-endpoint/glm-5.3-flash` for the measured phases.
> **Prompt verified.** The model stated the run token `967ddf85`, so it received the project instructions of this run.
> **Measured runtime tokens.** The settle step read every count from the store of the host that ran the phase.

## Operational Metrics Summary

Both columns were measured with the same file filter and the same test command,
so the delta is a difference between two implementations and not between two
rules.

| Metric Dimension | Plain Strategy | Skill-Guided Routine | Delta Variance |
|---|:-:|:-:|:-:|
| File-Content Tokens (FCT) | 3703 | 3615 | -88 (-2%) |
| Total Program Lines | 324 | 273 | -51 |
| Agent Runtime Tokens (ART) | 1902546 total tokens | 82 model turns over 4 phases, 4 passed | prompt 40330/pass |

## Runtime Cost Partitioning (ART breakdown)

| Project Target Module | Variant Strategy | Prompt Tokens | Completion Tokens | Cache Read Tokens | Combined Cost Overhead |
|---|---|:-:|:-:|:-:|:-:|
| python-http-server | plain | 22220 | 1894 | 66816 | **90930 tokens** |
| python-http-server | skill-guided | 39417 | 2576 | 366336 | **408329 tokens** |
| go-login-crud | plain | 30325 | 4173 | 225792 | **260290 tokens** |
| go-login-crud | skill-guided | 69356 | 11497 | 1062144 | **1142997 tokens** |


## Robustness Metrics

The score below is a text-level proxy, not a proof of design quality. The
feature detectors read the text of the source files, so a term in a comment
can earn what a real implementation earns. The test run is the only
behavioural proof in this report.


| Project Submodule Target | Strategy Variant | Files | Lines | Tokens | Unit Test Standing | Robustness Score |
|---|---|:-:|:-:|:-:|:-:|:-:|
| **python-http-server** | Plain Strategy | 2 | 101 | 1268 | `PASSED` | **66%** |
| **python-http-server** | Skill-Guided | 2 | 74 | 1125 | `PASSED` | **83%** |
| **go-login-crud** | Plain Strategy | 3 | 223 | 2435 | `PASSED` | **89%** |
| **go-login-crud** | Skill-Guided | 5 | 199 | 2490 | `PASSED` | **100%** |

## Feature Matrix Completeness

| Project Target | Strategy | Explicit Typing | Security Measures | Robustness Guardrails | Test Assertions |
|---|---|:-:|:-:|:-:|:-:|
| python-http-server | Plain | (-) | (-) | (+) | (-) |
| python-http-server | Skill-guided | (+) | (-) | (+) | (-) |
| go-login-crud | Plain | (+) | (+) | (+) | (-) |
| go-login-crud | Skill-guided | (+) | (+) | (+) | (-) |

## Variant Overview

This table lists every variant of the run. It carries no score and no rank.
The jh and lccst columns show what each skill produced on its own.

| Project Target | Variant | Files | Lines | Tokens |
| --- | --- | ---: | ---: | ---: |
| python-http-server | Plain | 2 | 101 | 1268 |
| python-http-server | jh | 2 | 82 | 1262 |
| python-http-server | lccst | 2 | 116 | 1512 |
| python-http-server | jh + lccst | 2 | 74 | 1125 |
| go-login-crud | Plain | 3 | 223 | 2435 |
| go-login-crud | jh | 4 | 200 | 2199 |
| go-login-crud | lccst | 4 | 299 | 2882 |
| go-login-crud | jh + lccst | 5 | 199 | 2490 |

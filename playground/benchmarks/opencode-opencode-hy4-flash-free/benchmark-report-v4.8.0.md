# LCCST Playground Benchmark Report

**Provider:** opencode
**Harness:** opencode
**Harness Version:** opencode v2.3.0 (/usr/bin/opencode)
**Model:** hy4-flash-free
**Requested Model ID:** opencode/hy4-flash-free
**Agent Tag:** opencode-opencode-hy4-flash-free
**Active Ecosystem MCPs:** lccst-telemetry
**Skill Protocol Engine:** v4.8.0
**Python Runtime:** 3.13.11 | **pnpm:** 12.21.0 | **Go:** 1.27.4-X:nodwarf5

> **Model verified.** The host store recorded `opencode/hy4-flash-free` for the measured phases.
> **Prompt verified.** The model stated the run token `71f4dbef`, so it received the project instructions of this run.
> **Measured runtime tokens.** The settle step read every count from the store of the host that ran the phase.

## Operational Metrics Summary

Both columns were measured with the same file filter and the same test command,
so the delta is a difference between two implementations and not between two
rules.

| Metric Dimension | Plain Strategy | Skill-Guided Routine | Delta Variance |
|---|:-:|:-:|:-:|
| File-Content Tokens (FCT) | 3602 | 3931 | +329 (+9%) |
| Total Program Lines | 288 | 325 | +37 |
| Agent Runtime Tokens (ART) | 2625376 total tokens | 107 model turns over 6 phases, 6 passed | prompt 33327/pass |

## Runtime Cost Partitioning (ART breakdown)

| Project Target Module | Variant Strategy | Prompt Tokens | Completion Tokens | Cache Read Tokens | Combined Cost Overhead |
|---|---|:-:|:-:|:-:|:-:|
| python-http-server | plain | 21598 | 6941 | 157696 | **186235 tokens** |
| python-http-server | skill-guided | 27604 | 8283 | 150016 | **185903 tokens** |
| react-timer | plain | 26421 | 9926 | 365312 | **401659 tokens** |
| react-timer | skill-guided | 26497 | 8114 | 292352 | **326963 tokens** |
| go-login-crud | plain | 41454 | 20839 | 504832 | **567125 tokens** |
| go-login-crud | skill-guided | 56387 | 29168 | 871936 | **957491 tokens** |


## Robustness Metrics

The score below is a text-level proxy, not a proof of design quality. The
feature detectors read the text of the source files, so a term in a comment
can earn what a real implementation earns. The test run is the only
behavioural proof in this report.


| Project Submodule Target | Strategy Variant | Files | Lines | Tokens | Unit Test Standing | Robustness Score |
|---|---|:-:|:-:|:-:|:-:|:-:|
| **python-http-server** | Plain Strategy | 2 | 52 | 725 | `PASSED` | **83%** |
| **python-http-server** | Skill-Guided | 2 | 72 | 1015 | `PASSED` | **83%** |
| **react-timer** | Plain Strategy | 3 | 36 | 555 | `PASSED` | **74%** |
| **react-timer** | Skill-Guided | 6 | 53 | 757 | `PASSED` | **100%** |
| **go-login-crud** | Plain Strategy | 2 | 200 | 2322 | `PASSED` | **100%** |
| **go-login-crud** | Skill-Guided | 2 | 200 | 2159 | `PASSED` | **100%** |

## Feature Matrix Completeness

| Project Target | Strategy | Explicit Typing | Security Measures | Robustness Guardrails | Test Assertions |
|---|---|:-:|:-:|:-:|:-:|
| python-http-server | Plain | (+) | (-) | (+) | (-) |
| python-http-server | Skill-guided | (+) | (-) | (+) | (-) |
| react-timer | Plain | (-) | (-) | (-) | (-) |
| react-timer | Skill-guided | (+) | (-) | (-) | (-) |
| go-login-crud | Plain | (+) | (+) | (+) | (-) |
| go-login-crud | Skill-guided | (+) | (+) | (+) | (+) |

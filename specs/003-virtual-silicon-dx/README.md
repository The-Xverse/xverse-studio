# Studio 003 — Virtual Silicon developer experience (allocation)

**Status:** authored allocation (successor 5 of the canonical package, final under the recorded closing rule); implementation not started; all acceptance NOT_RUN. This directory allocates Studio work for platform feature **025** without duplicating its requirements. Canonical specification, architecture, contracts, allowlist, acceptance and traceability: `xverse-platform/specs/025-virtual-silicon-dx/` (portable relative path `../../../xverse-platform/specs/025-virtual-silicon-dx/`).

## Read in order
1. Studio [AGENTS.md](../../AGENTS.md) and [constitution](../../.specify/memory/constitution.md); Studio 001 and 002 stay intact.
2. Canonical `START_HERE.md`, `spec.md`, `design.md` (vocabulary §1, preserved boundary and formal identity §2.3, setup flow §4.1, launcher §7.2), all `contracts/`, `tasks.md`, `acceptance.md`, `implementation-files.json`, `traceability.json`.
3. This allocation: [plan.md](plan.md), [tasks.md](tasks.md), [traceability.json](traceability.json).

## What Studio delivers in 003
- A separate top-level package `xverse_studio_dx` (`services/studio-api/src/xverse_studio_dx/`) and launcher `xverse-studio-dx`. The launcher parses only its own options and hands every other argument unchanged to the unchanged `xverse-studio` launcher, so every `xverse-studio` option (formal, Autoverse, backup/restore/migration) keeps its exact meaning and providers (canonical `design.md` §7.2, the normative option table). Options must be spelled in full (abbreviations are refused). It adds the developer lane (`--dx-renode-root`, `--dx-hdk`, `--dx-hdk-trust`, `--dx-policy`; the formal trio is only forwarded to Studio), the DX routes, the opt-in local client session (`--local-client`) with one-use browser sign-in, the `--formal-disposable-root` designation required by `xverse-dx test`, graceful shutdown on SIGINT/SIGTERM/SIGHUP, and the offline maintenance modes `--dx-prune-runtime-roots` and `--dx-settle-dead-dev-runs`. No file of the formal implementation inventory (`services/studio-api/src/xverse_studio/**`) changes, and `xverse-xdl` stays at its 024 pin, so the formal `implementationDigest`/`installationDigest` are unchanged.
- Provider `renode.verilator.dev` (developer lane) using the registered experiment-lite profile with its own session parameters; session templates (incl. the GDB forwarder and its fail-closed IP-aperture filter) are DX package code.
- Firmware admission through a local inbox and firmware/inbox maintenance (plan/apply); dev run records retire through the existing retention service.
- A fresh dev runtime root per launch (no maintenance after restarts); old roots kept for history and pruned offline (canonical `contracts/runtime-roots.md`).
- The `xverse-dx` CLI (incl. `retarget` after HDK upgrades or data-root moves, and headless formal-project creation for `test`) and VS Code template generation.
- A developer session panel with a hand-written typed client (`dxApi.ts`), lane badge and `?project=&run=` deep link.

## What Studio does not do
No byte change in `services/studio-api/src/xverse_studio/**`, in existing tests/scripts/generated contracts, or in Studio 001/002 spec directories; bootstrap login and existing routes unchanged; no browser debugger; no build execution; no Windows work (ADR-0069).

## Base
Spec commits live on `feature/virtual-silicon-dx` (created at `8a2d038d`). Implementation starts after the canonical DX-T003 step 0 rebase onto the final Studio M1 base `ed193be7bfc261cb9b9dd70bedd66e8786f447ed` on `feature/002-hardware-verification-workbench` (records the M1 code commit `d2f11311cf6058de34a0d9e4f2f7fb9376d305d3`).

## Model recommendation for the next step
Next: canonical DX-T003, then DX-T004 (Studio). Sol/high for bounded tasks; Astra/high for DX-T006 and the launcher/sign-in review.

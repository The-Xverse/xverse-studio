# STV-T007 independent implementation review, round 5 (repair successor r4)

- **Target:** Studio `feature/002-hardware-verification-workbench`, range `1464291c..16faac5a`.
  - Code/test commit `3c79ff0b` (`hardware_verification/reader.py`, `tests/integration/test_hardware_artifacts.py`).
  - Evidence commit `16faac5a`: `evidence/studio/002-hardware-verification/stv-t007-r4/`,
    `stv-t007-r3/SUPERSEDED.md` (new), `stv-t007-r2/SUPERSEDED.md` (corrected).
- **Repairs reviewed:** `stv-t007-review-round4.md` findings T7R4-01, T7R4-02, T7R4-03 and T7R4-05.
  T7R4-04 was applied in platform `db3f533fb` (A-006) and is out of scope here.
- **Scope (narrow, as instructed):** (1) reason-code derivation; (2) the finalized-root binding;
  (3) a recorded-settled but deleted root; (4) evidence text, sanitization and `SHA256SUMS`; (5) no regression
  in those reader paths for STV-T008 and STV-T009.
- **Out of scope (recorded residuals):** an actor who also rewrites the run record; runs settled before r3.
- **Mode:** read-only. Only committed content was reviewed. No repository file was modified.
  - Scratch: a `git archive 16faac5a` extraction, `git init` plus commit, the worktree `.venv`, `env.sh`, and
    `PYTHONPATH` set to the extraction's `services/studio-api/src`. The import path was confirmed to resolve to
    the extraction (`.../x/services/studio-api/src/xverse_studio/hardware_verification/reader.py`).
  - Reviewer probe files were written only into the scratch extraction. The scratch area was deleted afterwards.
- **Reviewer:** independent agent with no prior context. Date 2026-11-29.

## Counts

| Severity | Count |
| --- | --- |
| Blocker | 0 |
| Major | 0 |
| Nit | 3 |

## Verdicts on the round-4 findings

| ID | Round-4 severity | Verdict |
| --- | --- | --- |
| T7R4-01 | Major | **Resolved.** `hardware_codes` is gone; result `reasonCodes` = `lifecycle_codes` (from `execution.reasonCodes`) + reducer + integrity + reader-recomputed trace codes. The provider passes `[*execution.reasonCodes, *trace_codes]` to `finalize` (`evidence.py:976`), from the same `execution` dict that `_settle` persists. The reason-code sets in `models.py`, `evidence.py` and `execution.py` are identical (19 codes), and `trace_members` and `trace_projection` produce the same trace codes for none, unavailable, partial and complete. Nothing is lost for honest runs (probe P1 below). The forged-stream probe gives the honest result (committed test plus probe P6 on the user-stopped run). |
| T7R4-02 | Major | **Resolved.** A closed manifest under a recorded `hardwareEvidence` is `SOURCE_NOT_IMPLIED` unless the state is `complete` or `incomplete`. It is `SOURCE_STATE_DISAGREES` unless the manifest `evidenceStatus` (the raw Argus recorded status, which equals the `final.evidence_status` returned to the provider) equals that state. Provenance is not projected for these violations. The failed-writer substitution gives `invalid` and 409 for every member. The open-failure capture-only variant does too (probe P3). Aborted roots are unaffected and still read `invalid` with 409 (probe P2), so substituting an aborted root instead of a closed one is no bypass. |
| T7R4-03 | Nit | **Resolved.** A deleted, emptied or manifest-less root under a recorded `complete`/`incomplete` source is `invalid`, carries `RTL_ARTIFACT_UNAVAILABLE` and "recorded originals are missing", and nothing is served (all 409). See T7R5-01 for a small side effect of the new branch condition. |
| T7R4-05 | Nit | **Resolved.** `stv-t007-r2/SUPERSEDED.md` names `67b758ad`. `stv-t007-r3/SUPERSEDED.md` records the `notRun` and `reviewFindings` corrections without changing r3 bytes. The r4 manifest lists `reviewFindings`. A new small text inaccuracy is recorded as T7R5-02. |

## Findings

### T7R5-01: Nit. The new "not retained yet" branch now also covers a non-empty root that has no manifest

- **Location:** `reader.py` `evaluate_hardware_sources`, `elif hardware["availability"] == "unavailable" or not roles:`.
- **What happens:**
  - `roles` was set to `{}` just before, so `or not roles` is always true and the `elif` acts as a plain `else`.
  - For a root whose `manifest.json` is missing but whose members remain, under a record that is not settled
    (`state: failed`, or no `hardwareEvidence`), the result now carries "No hardware evidence source is retained
    for this run yet." Yet the same result reports `availability: available` with assessed `incomplete`.
  - Before r4, that limitation was emitted only for `availability: unavailable`.
- **Evidence (probe P5, `manifest-only-deleted` with `record=failed`):** `integrity: invalid`, all 409, plus the
  contradictory limitation. The result is never `valid` and no byte is served, so this is a wording issue only.
- **Repair (optional):** keep the original `elif hardware["availability"] == "unavailable"` guard for the
  "not yet" text and add the settled-record branch separately.

### T7R5-02: Nit. The r4 README claims that the r3 README gained the new binding row

- **Location:** `stv-t007-r4/README.md`: "The binding table in `reader.py` and in `../stv-t007-r3/README.md`
  gains the "finalized root" row."
- **Evidence:** `git diff 1464291c..16faac5a` does not touch `stv-t007-r3/README.md`, which is correct because
  that file is hash-locked by r3 `SHA256SUMS`. Only `reader.py` gains the row. No hash, count or result is
  affected.
- **Repair:** say that only `reader.py` gains the row, or note it in `stv-t007-r3/SUPERSEDED.md`.

### T7R5-03: Nit. One retained log line keeps a partial host-path fragment

- **Location:** `stv-t007-r4/commands/b.stdout.log` line 34 (pytest's truncated repr of `expected_environment`):
  `'HOME': '${MOUNT}<build-area>/renode.verilator/staging/...'`.
- **Evidence:**
  - pytest truncated the path in the middle, so the `${VSDX_ROOT}` substitution did not match.
  - The mount prefix itself is replaced. No account name, mount UUID, e-mail, token or key material remains.
    The manifest's sanitization note discloses the `${MOUNT}` case.
  - No other host string was found in either commit (searched for account, mount, home, tmp, hostname, e-mail
    and token patterns; the only hits are `${…}` placeholders and `<user>`).
- **Repair (optional):** also replace the private build-area directory names after `${MOUNT}` in truncated reprs.

## Verified (no finding)

### Reviewer probes on the `16faac5a` extraction (FRESH NATIVE m2r1-vcd / m2r1-none)

| Probe | Result |
| --- | --- |
| P1: original `run-finalized` codes vs result `reasonCodes`, honest runs | vcd-positive `[RTL_TRACE_PARTIAL]` = `[RTL_TRACE_PARTIAL]`; vcd-negative the same; trace-off `[]` = `[]`; vcd-stopped `[RTL_CANCELLED, RTL_TRACE_PARTIAL]` = same; m2r1-none `[]` = `[]`. All `valid`. |
| P2: failed-writer record plus an **aborted** root (forged provenance; forged provenance with a `run-finalized` event before abort; honest members) | All three: `invalid`, recorded/assessed `incomplete`, provenance not projected, all 6 downloads 409 (`ANNOTATION_ENVELOPE` from the internal `run-failed` event). Honest aborted reading is unchanged by r4 (no r4 hunk touches it). |
| P3: open-failure record (`provenance: not-retained`, `state: failed`, no set) plus a finalized capture-only root with the genuine capture and trace | `invalid`, `SOURCE_NOT_IMPLIED`, all 3 downloads 409 |
| P4: honest root under record state `not-written` / `failed` | `invalid`, `SOURCE_NOT_IMPLIED`, all 409 |
| P4: honest root under `incomplete` (no set) | `invalid`, `SOURCE_STATE_DISAGREES`, all 409 |
| P4: honest root under `complete` without the set, or with no `hardwareEvidence` | `valid`, all 200. These are the stated pre-r3 and record-absent residuals. |
| P5: root deleted / emptied / only `manifest.json` deleted, record `complete` or `incomplete` | `invalid`, `RTL_ARTIFACT_UNAVAILABLE`, "recorded originals are missing", all 6 downloads 409 |
| P5: the same damage, record `failed` | `invalid`, all 409; limitation "not retained yet" (see T7R5-01 for the manifest-only case) |
| P6: forged `finalize(["RTL_CLEANUP_FAILED"])` over byte-identical members on the user-stopped run | `valid`, codes `[RTL_CANCELLED, RTL_TRACE_PARTIAL]`, equal to the honest result |

- **Committed tests:**
  - `test_forged_event_stream_reason_codes_are_never_projected` (trace-off and vcd-positive) reproduces the
    round-4 probe: the result equals the honest one and downloads return the originals.
  - `test_finalized_root_for_a_failed_provider_writer_is_not_implied` covers both the substitution and
    `SOURCE_STATE_DISAGREES`.
  - `test_honest_native_runs_stay_valid_under_the_complete_binding` covers positive, IRQ-negative, trace-off,
    user-stopped and m2r1-none.
  - `test_missing_root_of_a_recorded_settled_source_is_invalid_not_not_yet` covers deleted and emptied roots.
- **Ordering note (no finding):** trace codes now follow reducer and integrity codes instead of preceding them.
  - The contract fixes only the vocabulary, uniqueness and the first-16 rule. STV-T008's `native_source` does
    not consume `reasonCodes`.
  - For every honest native run here, the order is unchanged (P1).

### Regression (reviewer runs on the extraction, with the worktree `.venv` and `env.sh`)

| Suite | Result |
| --- | --- |
| `test_hardware_artifacts.py`, `test_hardware_retention.py` (command `a`) | **104 passed, exit 0** (146 s). Matches the evidence. |
| `test_hardware_external_import.py`, `test_hardware_comparison.py` (STV-T008, command `j`) | **81 passed, exit 0** (72 s). Matches. |
| `test_hardware_rerun.py` (STV-T009, command `k`) | **23 passed, exit 0** (164 s). Matches. |

### Evidence

- **Clean archive** (`git archive 16faac5a`):
  - `stv-t007-r4/SHA256SUMS` checks **12/12 OK**, and the listed set equals the file set.
  - r3 still checks 23/23 and r2 23/23. In both, `SUPERSEDED.md` is the only unlisted file, as stated.
- **Manifest logs:** every command log (`a`, `b`, `b2`, `j`, `k`, stdout and stderr) matches its recorded
  retained size and SHA-256.
  - Exit codes: `a`, `b2`, `j` and `k` exit 0; `b` exits 1.
  - Pass counts: 104, 273 + 1 failed, 2, 81 and 23, for a total of 481 passed plus 1 failed, as stated.
- **The `b` failure:** it is the disclosed STV-T004 `max_gap` 10.44 ms > 10 ms timing assertion, in a path that
  r4 does not touch. Its isolated rerun `b2` passed 2/2.
- **Candidate identity:** the verified revision is `3c79ff0b`, with a clean tree before and after. The repair
  commit changes only the two stated files.

## Not reviewed / NOT_RUN by the reviewer

- Command `b` (provider/evidence suites), `c`, `d`, `e`-`h`: not re-run; r4 changes no provider, contract or
  frontend file.
- Windows (ADR-0069).

**Totals:** Blocker 0 · Major 0 · Nit 3 (T7R5-01, T7R5-02, T7R5-03).

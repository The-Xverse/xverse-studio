# Studio002 acceptance witnesses

Every row is **NOT_RUN**. Normative case definitions remain in [canonical §12](../../../xverse-platform/specs/024-rtl-verification-studio/design_draft.md#12-verification-and-evidence-requirements); these rows identify the Studio witness or upstream dependency. They neither duplicate a new acceptance system nor promote prior reference/Studio001 evidence.

M1 is not complete until RV-AC08 demonstrates the real browser→backend→public Maestro→Renode/RTL→Argus→browser path for both cases, with the canonical ownership and evidence checks. No screenshot-only, fixture-only, skipped, mocked or missing-environment result establishes a live case. Component evidence may cover a scoped portion of a shared case; only the complete canonical witness can close its final status.

| Canonical case | Studio witness / dependency | Current status |
| --- | --- | --- |
| RV-AC01 | Consume the verified exact pair, reference provenance and collision disposition; no Studio acceptance inherited. | NOT_RUN |
| RV-AC02 | UI/source/CLI compile the same authored bytes; a layout-only change preserves executable identity. | NOT_RUN |
| RV-AC03 | Unsupported profile/graph/bus/reset/clock/path/command intent remains preserved but cannot launch. | NOT_RUN |
| RV-AC04 | Enrollment/import metadata is inert; independent host trust, actual bundle/runtime closure identity and unsafe-alias/self-consistent-forgery failures are checked. | NOT_RUN |
| RV-AC05 | Changed or expired inputs, tools, schemas, provider or enrollment invalidate start. | NOT_RUN |
| RV-AC06 | Actual direct native execution produces both complete positive and expected-negative captures; no synthesized reads. | NOT_RUN |
| RV-AC07 | Consume platform-owned RTL/reset/MMIO evidence on the assembled reference; no extra bus claim. | NOT_RUN |
| RV-AC08 | Real browser journey executes both cases, operates stop/cancel by keyboard, reconnects and reloads retained results. | NOT_RUN |
| RV-AC09 | One active run, cumulative claim128/129 admission boundary and stable idempotency; no root rotation or duplicate launch on lost acknowledgement. | NOT_RUN |
| RV-AC10 | Observe capture-wait/public-stop release, immediate-exit and capture/observe/cancel races, delayed-ready cancellation and measured cooperative request-to-release budgets; timeout/unknown never pass. | NOT_RUN |
| RV-AC11 | Lost pidfd/owner, dead task, uncertain cleanup and invalid recovery remain unknown/fenced. | NOT_RUN |
| RV-AC12 | Two public Argus sources have distinct IDs/roles and matching run/plan; input semantics stay separate. | NOT_RUN |
| RV-AC13 | Tampered/missing/truncated evidence degrades current integrity without rewriting the originals. | NOT_RUN |
| RV-AC14 | Firmware outcome, expected-case assessment, process, cleanup and integrity remain independent; mailbox/IP results are distinct. | NOT_RUN |
| RV-AC15 | Requested duration is not labeled an observed clock; missing mappings prevent timing claims and large ticks remain exact. | NOT_RUN |
| RV-AC16 | Consume actual bounded optional VCD evidence from platform; trace-off remains default and truncation remains partial. | NOT_RUN |
| RV-AC17 | Verify manifest-bound download, unsafe paths/types/limits/hash refusal, and retained backup/restore. | NOT_RUN |
| RV-AC18 | Read original capture/provenance/build receipts without tools and without effects; rerun makes a fresh run/permit and rejects stale/missing original artifacts. | NOT_RUN |
| RV-AC19 | Retain synthetic normalized report plus original bytes/hash and label user-normalized producer assertions. | NOT_RUN |
| RV-AC20 | Reject malformed/oversized/unknown/duplicate/nonfinite/unsafe imports and prove no execution from import. | NOT_RUN |
| RV-AC21 | Test exact status precedence, one canonical case/two phases, firmwareVerdict axis, equal negative signatures, unknown verdict and multi-case/renamed rejection; no timing parity. | NOT_RUN |
| RV-AC22 | Use exact contracts/linux-regression-selection.md selectors/exclusions at the exact pair; unavailable live lanes remain NOT_RUN, Windows frozen. | NOT_RUN |
| RV-AC23 | Bind source/test/browser/native evidence, original review findings and successor repairs; explicit user acceptance precedes integration. | NOT_RUN |
| RV-AC24 | M3a reviews public GPIO/UART contracts before admission; M3b requires the private target packet and reviewed contract before user IP/HAL/Palladium claims. | NOT_RUN |

## Required environment and records

M1 live cases require the admitted native Linux host, selected Studio/SDK candidate, qualified direct apphost and immutable reference package, an actual browser, actual ELF/native RTL artifacts and both original evidence stores. M2 parser/comparator tests may use labeled synthetic external reports; those tests cannot establish a real Palladium match. Actual user target integration is a future M3b dependency, not an invented fixture.

Retain exact source hashes and dirty-state evidence, invocation argv/environment/tool identities/exit status, source/artifact and log hashes, run IDs, bounded native capture/Argus records, browser test traces, cleanup observations and original review findings. Historical original versus sanitized public-copy hashes stay separate. A new candidate re-runs only affected checks and records remaining limits.

## Outcome interpretation

- An expected disconnected-IRQ failure can pass its test only when the complete canonical failure signature is observed. Firmware FAIL remains visible; this is not a healthy-platform success.
- The selected public handle does not expose a return code: show null plus explicit unavailability. An exit before owned cleanup is unexpected failure, even with a complete capture. Missing or invalid source evidence is indeterminate/error; mismatch is fail. A retained observed firmware PASS does not erase unknown cleanup or invalid integrity.
- `requestedVirtualTimeNs` is a requested duration. Do not manufacture a source-clock sample, CPU-cycle mapping or timing comparison.
- External bytes/hash integrity does not authenticate a Palladium producer or a user-provided semantic normalization.
- Windows is FROZEN, not passed, removed or newly gated. Do not run its native or portable policy tests under this feature.

## Review state

This companion is authored material, not an independent review report. Independent EGM/design and implementation reviews remain governed by the canonical package. User acceptance of an exact assembled implementation pair and main integration are later gates; no such acceptance is asserted here.


## First-project and readback refinements

AC02/03/04/05/08/17 cover static unresolved identities, enrolled inventory, pre-run original receipt/provenance GET, source PUT revision chaining, partial/ambiguous/concurrent saves, draft preservation and explicit reload/reconciliation. AC20 covers immutable original import plus fresh current projection, including identical retry after tampering or removal. AC24 remains the M3 target gate. The synthetic Argus protocol probe does not close AC12; all rows remain NOT_RUN.

## Exact qualification binding

The exact verificationReceiptDigest is defined in [verification-receipt.md](../../../xverse-platform/specs/024-rtl-verification-studio/contracts/verification-receipt.md): canonical bytes of the complete embedded build-receipt.json.verification object, compared to independent host trust. RV-T004 produces native qualify proof before M1; STV-T002 validates the selected clean source/build/tool/artifact/trace identities and original direct-capture witnesses. No extra package member, implicit latest receipt, stale legacy proof or Studio-runtime prerequisite is introduced. The example/schema checks are not executed qualification or acceptance.

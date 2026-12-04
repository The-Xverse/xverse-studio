# Hardware verification: Studio002 entry point

Status: **plan-only companion; implementation and acceptance NOT_RUN**.

Read [Studio002 README](../../specs/002-hardware-verification-workbench/README.md), then the [canonical platform024 design](https://github.com/The-Xverse/xverse-platform/blob/e1d5e77e00614b332c0e488be00c1c697233c968/specs/024-rtl-verification-studio/design_draft.md) and its reviewed contracts, file allowlist, source inventory and Codex handoff. The portable package expects sibling `xverse-platform/` and `xverse-studio/` repository directories; for differently named local checkouts resolve the same repository-relative paths from the package manifest.

The selected source pair is Studio `00569aaef5bf5a52de5199cd6ffa947656af7989` with platform SDK `7e6f91e385f836f0f0e944b8c830aee930f5c771`. Platform024 owns shared requirements/architecture/M0. Studio002 allocates STV-T001–STV-T010; it does not replace [the existing Studio entry point](START_HERE.md), regenerate001 or close T001–T100.

M1 requires actual Studio-to-native-firmware/RTL-to-Argus results for positive and expected disconnected-IRQ cases. The earlier standalone reference is separate provenance. Builds remain explicit native recipes; Studio admits immutable reference packages. M2 adds bounded artifact/normalized-comparison work. M3a first admits public GPIO/UART through separate reviewed contracts; real user IP/HAL and actual Palladium comparison are M3b inputs and acceptance.

Windows work remains frozen under [ADR-0069](../architecture/ADR-0069-windows-work-hold.md), including portable Windows-policy tests. Preserve its obligations without new work or gates. Use only the exact Linux regression selectors/exclusions in the canonical contracts/linux-regression-selection.md ledger. Read all canonical contracts, including independent host trust, exact XDL, capture/provenance and finite public-stop completion. Source IDs and result dimensions must match those contracts.

Select `SPECIFY_FEATURE_DIRECTORY=specs/002-hardware-verification-workbench` for optional helpers, with `SPECIFY_FEATURE_NO_PERSIST=1` for read-only checks. Do not rerun initialization. The current `scripts/validate_spec_package.py` targets001 explicitly and cannot certify002. This document is a companion author allocation; independent canonical EGM reports and their actual disposition are retained in platform024/egm. Follow that review status and the separate exact-candidate runtime acceptance process.


Read enrollment-authoring.md and its schema for the first static project, enrolled inventory and pre-run receipt/provenance GET. Source Apply uses existing Deployment then Scenario PUTs with chained revisions; incomplete or conflicting saves require reconciliation. Import-result/comparison-result define immutable record and fresh current readback, including retries. The Argus protocol-only author probe does not establish hardware/Studio behavior or close AC12.

The canonical EGM design review is complete and CONVERGED. Verify the current documents against the final recorded manifest and proceed to M0, then the mandatory Studio M1 flow. Preserve both review cycles. A changed design needs affected review; unchanged reviewed content does not require starting the completed cycle again. Product acceptance remains NOT_RUN.

Read verification-receipt.md/schema/examples for the embedded native qualification proof and exact canonical digest. STV-T002 must verify it against independent trust; the old standalone result or a different build receipt cannot satisfy it. Native M0 qualify/package precedes Studio M1, and the fixed package member/path counts do not expand.

Mandatory additional reads in canonical contracts/: installation-identity.md and installation-identity-examples.json; qualification-identities.md and qualification-identity-examples.json; build-receipt.md, build-receipt.schema.json and build-receipt-examples.json. Keep stable provider installation identity distinct from native qualification identity; the closed outer receipt embeds the verified proof. The 84-path production allowlist and 24 NOT_RUN cases remain unchanged. Studio M1 remains required, Windows remains frozen and no remote publication has occurred.

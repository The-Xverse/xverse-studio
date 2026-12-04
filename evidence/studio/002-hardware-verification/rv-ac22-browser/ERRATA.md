# Errata (STV-T010 review round 3; this note is not in this bundle's `SHA256SUMS`, whose bytes are unchanged)

- **T10R3-01:** the README states "RV-AC22 is therefore partial only for live Autoverse and Windows". This is
  **withdrawn**. RV-AC22 is PARTIAL with live Autoverse and Windows NOT_RUN. It also carries residuals that are
  pending the user's explicit disposition at RV-T006, and no rule pre-accepts them:
  - the 10 browser failures of `c1-linux-selection`, 4 of them in the comparison suite;
  - A2-K5.
- **Classification basis:** the "identical at base `00569aa`" basis cited here came from `../stv-t010/commands/e1-base-browser/`.
  That run had a limitation which this README omits: it used the candidate `.venv` (SDK `ba3439a7`), and its children started
  with `-I` imported the candidate's editable install. A fresh base run with its own environment replaces it as the
  classification basis: `../rv-ac22-base/`.
- **Substitution:** the 81-selector Studio Linux selection was not run as its own command. It is covered by the passing
  A-002 §9 full suite in `../a002-s-r/` (128 passed + A2-K5, none missing).
- **Scope of E2:** E2's original text did not cover these browser sets. A-002 erratum note E2a (platform `5f005e01d`) now
  covers them. Set 1, voided under that scope, had outcomes identical to set 2.
- **Missing witnesses:** this bundle has no installed-SDK witness of its own (it cites `../a002-s-r/gate/import-identity.txt`)
  and no platform state after the run. The base bundle (`../rv-ac22-base/`) records its installed SDK and base git state inside itself. A platform state does not apply to a Studio base run.
- **Isolation audit (orchestrator alert):** this bundle's wrapper did not see the other agent's launcher, gdb or
  plain node processes. Compared against that agent's own run records:
  - set 2 (14:08:06–14:36:12Z) had **no overlap**; the agent was waiting on `HOST-RESERVED`;
  - set 1 (already void) overlapped the agent's evidence run from 13:39:07Z until at least 13:39:39Z (post-processing), so it is also invalid under E1.

  See `../rv-ac22-base/README.md`.

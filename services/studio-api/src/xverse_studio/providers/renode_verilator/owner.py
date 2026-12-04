"""Persistent backend-lifetime owner of the `renode.verilator` public Maestro service (STV-T004).

Platform 024 design section 7 and section 9, contracts/runtime-and-evidence.md "Installed
descriptor and native authority". One `RenodeVerilatorOwner` retains one `PublicExecutionService`
(max runtime 30 s, cleanup budget 5 s) over a fixed provider-owned root, and one router registered
as the public runtime provider that dispatches each callback to the original per-run context.

Ownership rules:
- one active run per installation; one unresolved context fences the provider;
- a backend task that ended without settling, an unknown cleanup or a predecessor owner record that
  is not verifiably resolved fences every later run (`RTL_OWNER_RECOVERY_REQUIRED`); no PID, name or
  record ever restores signalling authority;
- cumulative execution claims are bounded at 128 per service root, including completed runs.

Claim capacity: the public SDK exposes no supported enumeration of a service root's durable claims
(`PublicExecutionService.read/inspect_recovery/recovery_status` take one known run ID). The owner
therefore counts the claims it durably attempted under its own provider-owned record
(`owner-claims.json`, beside — never inside — the service root) and verifies each attempted entry
only through public `read(runId)`. It cannot observe claims another owner created in the same root;
the SDK's own refusal of the 129th claim (`MPX-RUN-LIMIT`) remains the final backstop and is mapped
to `RTL_RUN_ROOT_FULL`.

Fresh-run policy (STV-T009, design section 4 RV-FR-013 / section 12 RV-AC18): every dispatch,
including an explicit frozen rerun, is a new execution. The existing generic frozen rerun contract
(`runs/frozen.py`) is advertised only when this owner is installed (`RERUN_CONTRACT`); the generic
rerun path has already verified the original frozen inputs against the current enrollment and
performed a full fresh preflight before this owner sees the child. The owner then admits it only if:
- its run ID and start operation ID were never dispatched, claimed or granted a permit by this owner,
  and the public service root holds no claim for that run ID (checked again before the public start);
- a rerun's recorded lineage names a different source run and snapshot, the source run is not active
  here, and the source claim, when this owner recorded one, is `released` (never `attempted` or
  `unresolved`: unknown ownership refuses activation);
- the single-use `HostExecutionPermit` and the original `OwnedChild` were never registered for another
  run. Original permits and child handles are never copied, replayed or reconstructed.
A refusal happens before any acquisition and acquires nothing. Every `prepare_task` refusal and every
fresh-run, permit, handle and pre-start read refusal keeps its code and reason in the bounded
`describe()["refusals"]` record (generic dispatch reports only `PROVIDER_TASK_PREPARATION_FAILED`). The request is read and verified outside the owner lock.
The bounded in-memory record is never pruned; when full, the owner refuses new runs instead of
forgetting (`RTL_FRESH_RUN_REQUIRED` / `record-full`, also reported by readiness). A backend restart
starts an empty record: freshness then rests on the durable ledger, the public no-claim read and the
`PRIOR_CLAIMS_NOT_RETIRED` fence. A child handle that was already registered is never released or
stopped by the refusing run: ownership becomes unknown, the owner is fenced and the handle is kept in a
bounded quarantine (`describe()["quarantine"]`); nothing ever signals it. Host maintenance closes a
quarantined descriptor only for a registration fault (`CHILD_REGISTRATION_FAILED`: this run's own new child,
never held by any run) and only after the process is observed exited (`release_quarantined_exited`). A handle
refused as `CHILD_HANDLE_REUSED` or `CHILD_ALREADY_BOUND` may be another run's original child: it is held,
never observed, stopped or closed by maintenance, so no descriptor is closed twice (review T10-03). The run
fails with result code `RTL_SOURCE_CHANGED` (the closed result vocabulary) and the registry's own reason
token, which equals the reason of the owner's refusal record and fence (review T10-04).
`RTL_FRESH_RUN_REQUIRED` is a provider-internal code outside the contract's closed vocabularies (a
recorded deviation). As a `Problem` code it never reaches HTTP transport (generic dispatch reports
`PROVIDER_TASK_PREPARATION_FAILED`) or the hardware-result `reasonCodes`; it does reach HTTP bodies as the
readiness diagnostic for `record-full` (inside preflight diagnostics and `ADMISSION_REJECTED`), and it is
written to `run.reason` on a pre-claim RunDriver refusal.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import threading
import uuid

from xverse.maestro.execution import ExecutionInputError, PublicExecutionService, RecoveryProviderBinding

from xverse_studio.providers.backend_task import BackendTask
from xverse_studio.runs.frozen import CONTRACT as FROZEN_RERUN_CONTRACT
from xverse_studio.security.managed_io import SafeIOError, atomic_write, make_directory
from xverse_studio.storage.core import Problem, canonical, digest

from .enrollment import INSTALLATIONS
from .execution import CLEANUP_SECONDS, WALL_SECONDS, RenodeRun, RunDriver, TerminalIntent
from .installation import PROVIDER_ID, PROVIDER_VERSION, InstallationError, read_file, strict_json

MAX_CLAIMS = 128
LEDGER_SCHEMA = "xverse.rtl-owner-claims/1.0"
LEDGER_NAME = "owner-claims.json"
LEDGER_LIMIT = 64 * 1024
CLAIM_STATES = ("attempted", "released", "unresolved")
RUNTIME_PARTS = ("platform-runtime", PROVIDER_ID)

# STV-T009: the existing generic frozen rerun contract, admitted for this provider version only.
RERUN_CONTRACT = {**FROZEN_RERUN_CONTRACT, "sourceVersions": [PROVIDER_VERSION]}
FRESH_RUN_CODE = "RTL_FRESH_RUN_REQUIRED"
APPROVAL_PREFIX = PROVIDER_ID + ":authenticated-start:"  # adapter.PERMIT_APPROVAL up to the operation
FRESH_RECORD_LIMIT = 1024          # dispatches admitted by one owner lifetime; never pruned
RECORD_FULL = "record-full"
REFUSAL_LIMIT = 128                # retained refusal reasons (oldest dropped; diagnostics only)
QUARANTINE_LIMIT = MAX_CLAIMS      # refused handles kept unsignalled (each refusal also fences)
REQUEST_LIMIT = 16 * 1024 * 1024   # the adapter's bound for the backend-owned request.json
LINEAGE_KEYS = ("sourceRunId", "parentSnapshotId", "sourceSnapshotDigest", "rerunOperationId")
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class FreshRunRefusal(ExecutionInputError):
    """A dispatch that would reuse an identity, permit or child handle, or adopt unknown ownership."""

    def __init__(self, code, reason):
        self.code, self.reason = code, reason
        super().__init__(code)


def _unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def request_lineage(root, admission):
    """Re-read the backend-owned request: `(lineage or None, requestDigest)`. Never under the owner lock.

    The request must still be the admitted one: its bytes reproduce the digest that `admit_dispatch`
    admitted (review T9R2-04), and run, operation, snapshot and configuration still agree.
    Lineage is accepted only complete and well formed; a partial lineage is refused, never ignored.
    """
    try:
        data, _size, _value = read_file(Path(root) / "request.json", REQUEST_LIMIT, "RUN_REQUEST")
        if "sha256:" + hashlib.sha256(data).hexdigest() != admission.request_digest:
            raise ValueError("request bytes are not the admitted ones")
        request = json.loads(data, object_pairs_hook=_unique_pairs)
        snapshot = request["snapshot"]
        frozen = {key: value for key, value in snapshot.items() if key != "snapshotDigest"}
        if (request["runId"] != admission.run_id or request["operationId"] != admission.operation_id
                or snapshot.get("snapshotId") != admission.snapshot_id
                or snapshot.get("snapshotDigest") != digest(frozen)
                or digest(request["configuration"]) != digest(admission.configuration)):
            raise ValueError("request changed")
    except (InstallationError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise FreshRunRefusal("RTL_SOURCE_CHANGED", "RUN_REQUEST_CHANGED") from None
    request_digest = "sha256:" + hashlib.sha256(data).hexdigest()
    present = [key for key in LINEAGE_KEYS if key in snapshot]
    if not present:
        return None, request_digest
    lineage = {key: snapshot.get(key) for key in LINEAGE_KEYS}
    if (len(present) != len(LINEAGE_KEYS)
            or any(type(lineage[key]) is not str or not _IDENTIFIER.fullmatch(lineage[key])
                   for key in ("sourceRunId", "parentSnapshotId", "rerunOperationId"))
            or type(lineage["sourceSnapshotDigest"]) is not str
            or not _DIGEST.fullmatch(lineage["sourceSnapshotDigest"])):
        raise FreshRunRefusal(FRESH_RUN_CODE, "RERUN_LINEAGE_INVALID")
    return lineage, request_digest


def runtime_root_for(enrollment):
    """`<data>/platform-runtime/renode.verilator`, fixed per data root (never per enrollment).

    The data root is the anchor the enrollment's private installation was published under
    (`<data>/provider-installations/renode.verilator/<manifest>`). A fixed path means re-enrollment,
    restart or a changed installation identity cannot rotate to a fresh claim root.
    """
    staged = Path(enrollment.staged_directory)
    parents = staged.parents
    if len(parents) <= len(INSTALLATIONS) or tuple(p.name for p in parents[:len(INSTALLATIONS)][::-1]) != INSTALLATIONS:
        raise InstallationError("RTL_INSTALLATION_UNAVAILABLE", "DATA_ROOT_UNRESOLVED")
    data_root = parents[len(INSTALLATIONS)]
    return data_root, data_root.joinpath(*RUNTIME_PARTS)


def parse_claim_record(data):
    """The one strict parser of `owner-claims.json` bytes: `{runId: status}` or ValueError.

    Used by the owner itself and, unchanged, by retention proofs and private backup/restore fences
    (STV-T007 review T7-07): strict UTF-8 JSON without duplicate keys, exact keys, the fixed schema and
    provider, at most 128 unique nonempty run IDs and only the closed claim states.
    """
    try:
        value = strict_json(data, LEDGER_LIMIT, "OWNER_RECORD")
    except InstallationError:
        raise ValueError("OWNER_RECORD_INVALID") from None
    if (type(value) is not dict or set(value) != {"schemaVersion", "providerId", "claims"}
            or value["schemaVersion"] != LEDGER_SCHEMA or value["providerId"] != PROVIDER_ID
            or type(value["claims"]) is not list or len(value["claims"]) > MAX_CLAIMS):
        raise ValueError("OWNER_RECORD_INVALID")
    entries = {}
    for item in value["claims"]:
        if (type(item) is not dict or set(item) != {"runId", "status"} or type(item["runId"]) is not str
                or not item["runId"] or item["status"] not in CLAIM_STATES or item["runId"] in entries):
            raise ValueError("OWNER_RECORD_INVALID")
        entries[item["runId"]] = item["status"]
    return entries


class ClaimLedger:
    """Provider-owned durable record of the claims this owner attempted in its service root."""

    def __init__(self, data_root, path):
        self.data_root = Path(data_root)
        self.path = Path(path)
        self.entries = {}
        self._load()

    def _load(self):
        try:
            data, _size, _value = read_file(self.path, LEDGER_LIMIT, "OWNER_RECORD")
        except InstallationError as error:
            if error.reason == "OWNER_RECORD_MISSING":
                return
            raise InstallationError("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID") from None
        try:
            self.entries = parse_claim_record(data)
        except ValueError:
            raise InstallationError("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID") from None

    def count(self):
        return len(self.entries)

    def _write(self, entries):
        payload = {"schemaVersion": LEDGER_SCHEMA, "providerId": PROVIDER_ID,
                   "claims": [{"runId": key, "status": value} for key, value in entries.items()]}
        try:
            atomic_write(self.data_root, self.path, canonical(payload).encode())
        except (SafeIOError, OSError):
            raise InstallationError("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_WRITE_FAILED") from None
        self.entries = entries

    def set(self, run_id, status):
        entries = dict(self.entries)
        if run_id not in entries and len(entries) >= MAX_CLAIMS:
            raise InstallationError("RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED")
        entries[run_id] = status
        self._write(entries)

    def discard(self, run_id):
        if run_id in self.entries:
            entries = dict(self.entries)
            entries.pop(run_id)
            self._write(entries)


class RuntimeRouter:
    """The single public runtime provider registered in the persistent service.

    Pure admission (effective configuration, phase expansion) is the exact STV-T003 mapping, so the
    service's fresh re-preparation equals the admitted one. Effectful callbacks select the original
    per-run context by run ID; a missing context is refused, never reconstructed.
    """

    provider_id = PROVIDER_ID

    def __init__(self, inputs):
        self.inputs = inputs
        self.implementation_digest = inputs.implementation_digest
        self.contexts = {}

    def context(self, run_id):
        try:
            return self.contexts[run_id]
        except KeyError:
            raise ExecutionInputError("RTL_ORIGINAL_CONTEXT_UNAVAILABLE") from None

    @property
    def installation_digest(self):
        # Only one run may be active; any other number of retained contexts fences activation.
        if len(self.contexts) != 1:
            raise ExecutionInputError("RTL_ORIGINAL_CONTEXT_UNAVAILABLE")
        return next(iter(self.contexts.values())).installation_digest()

    def prepare_effective_configuration(self, submission, inspection):
        return self.inputs.prepare_effective_configuration(submission, inspection)

    def lifecycle_phases(self, configuration, prepared):
        return self.inputs.lifecycle_phases(configuration, prepared)

    def validate_runtime(self, configuration, prepared):
        return self.context(prepared.submission.run_id).validate_runtime(configuration, prepared)

    def dispatch(self, phase, configuration, context):
        return self.context(context.run_id).dispatch(phase, configuration, context)

    def cleanup(self, phase, configuration, context):
        return self.context(context.run_id).cleanup(phase, configuration, context)

    def observe_runtime(self, configuration, context):
        return self.context(context.run_id).observe_runtime(configuration, context)


class RenodeVerilatorOwner:
    """Owner seam used by `adapter.RenodeVerilatorProvider`.

    `prepare_task(root, admission) -> BackendTask`, `assert_available()`, `claims_used() -> int`,
    `close() -> bool`. Construction never raises: an unavailable record latches a fence instead.
    """

    def __init__(self, provider):
        self.provider = provider
        self.enrollment = provider.enrollment
        self.owner_id = "owner-" + uuid.uuid4().hex
        self.router = RuntimeRouter(provider.inputs)
        self.service = None
        self.task = None
        self.closed = False
        self.fence = None
        self.outcomes = {}
        # STV-T009 fresh-run record: run ID -> identities this owner granted (bounded, never pruned).
        self.fresh = {}
        self._operations = {}
        self._permit_ids = set()
        self._permit_digests = set()
        self._approvals = set()
        self._child_references = set()
        self.refusals = {}
        self.quarantine = {}
        self._lock = threading.RLock()
        try:
            self.data_root, self.runtime_root = runtime_root_for(self.enrollment)
            self.service_root = self.runtime_root / "service"
            self.staging_root = self.runtime_root / "staging"
            for path in (self.runtime_root, self.service_root, self.staging_root):
                make_directory(self.data_root, path, parents=True)
            self.ledger = ClaimLedger(self.data_root, self.runtime_root / LEDGER_NAME)
        except InstallationError as error:
            self.ledger = None
            self.fence = (error.code, error.reason)
            return
        except (SafeIOError, OSError):
            self.ledger = None
            self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "RUNTIME_ROOT_UNAVAILABLE")
            return
        prior = dict(self.ledger.entries)
        if any(status != "released" for status in prior.values()):
            # A predecessor's unsettled claim: its original handles are gone; never adopt them.
            self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "PRIOR_OWNER_UNRESOLVED")
        elif prior:
            self._recognize_retirements(prior)

    # -- service ----------------------------------------------------------------------

    def _host(self):
        from .preparation import inspection_host

        return inspection_host(self.provider.inputs, self.provider.host_id, self.provider.schema_pins)

    def _new_service(self, host):
        return PublicExecutionService(
            self.service_root, host, (self.router,), max_runtime_seconds=WALL_SECONDS,
            cleanup_budget_seconds=CLEANUP_SECONDS,
            recovery_bindings=(RecoveryProviderBinding(PROVIDER_ID, self.enrollment.installation_digest),))

    def _recognize_retirements(self, prior):
        """Prior released claims admit new activation only through verified public retirements.

        Creating a retirement is explicit host maintenance outside this owner; it never deletes or
        rotates a claim, so capacity is not restored either.
        """
        try:
            service = self._new_service(self._host())
        except ExecutionInputError:
            self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "SERVICE_ROOT_UNAVAILABLE")
            return
        try:
            verified = all(service.recovery_status(run_id).get("retirement") == "verified" for run_id in prior)
        except Exception:
            verified = False  # an unreadable retirement never grants activation
        if verified:
            self.service = service
        else:
            service.close()
            self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "PRIOR_CLAIMS_NOT_RETIRED")

    def _service_instance(self, host):
        if self.service is None:
            self.service = self._new_service(host)
        elif self.service.host != host:
            raise InstallationError("RTL_INSTALLATION_CHANGED", "INSPECTION_HOST_CHANGED")
        return self.service

    # -- adapter seam ------------------------------------------------------------------

    def assert_available(self):
        """Raise `InstallationError` when no new run can ever be admitted without maintenance.

        Busy and capacity are separate readiness facts, enforced again by `prepare_task`.
        """
        with self._lock:
            if self.fence is not None:
                raise InstallationError(*self.fence)
            if self.closed:
                raise InstallationError("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_CLOSED")
            if self.router.contexts and (self.task is None or self.task.poll() is not None):
                # The backend task ended (or never acknowledged) with an unsettled original context.
                self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "BACKEND_TASK_LOST")
                raise InstallationError(*self.fence)
            if len(self.fresh) >= FRESH_RECORD_LIMIT:
                # Not a fence: a backend restart starts a new record (the ledger fence then applies).
                raise InstallationError(FRESH_RUN_CODE, RECORD_FULL)

    def claims_used(self):
        with self._lock:
            if self.ledger is None:
                raise InstallationError(*(self.fence or ("RTL_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID")))
            return self.ledger.count()

    def prepare_task(self, root, admission):
        """Return the existing BackendTask for one admitted run; refuse before any acquisition."""
        root = Path(root)
        try:
            # Bounded file read and digests happen outside the owner lock (design section 7).
            verified = request_lineage(root, admission)
        except FreshRunRefusal as error:
            raise self._refused(admission.run_id, error) from None
        with self._lock:
            try:
                self.assert_available()
            except InstallationError as error:
                self.record_refusal(admission.run_id, error.code, error.reason)
                raise Problem(error.code, "The native owner cannot admit a run: " + error.reason, 409) from None
            run_id = admission.run_id
            if self.task is not None and self.task.poll() is None:
                raise self._problem(run_id, "RTL_OWNER_BUSY", "ACTIVE_RUN", "One native reference run is already active.")
            if run_id in self.ledger.entries or run_id in self.router.contexts:
                # A repeated dispatch of one run never acquires twice.
                raise self._problem(run_id, "RTL_OWNER_BUSY", "ALREADY_DISPATCHED",
                                    "This run was already dispatched to the native owner.")
            if self.ledger.count() >= MAX_CLAIMS:
                raise self._problem(run_id, "RTL_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED",
                                    "The provider run root holds 128 retained claims.")
            if root.name != run_id:
                raise self._problem(run_id, "RTL_SOURCE_CHANGED", "RUN_DIRECTORY_MISMATCH",
                                    "The run directory does not match its admission.")
            try:
                lineage = self.admit_fresh(admission, verified)
            except FreshRunRefusal as error:
                raise self._refused(admission.run_id, error) from None
            try:
                service = self._service_instance(admission.preparation.host)
            except (InstallationError, ExecutionInputError) as error:
                raise self._problem(run_id, "RTL_OWNER_RECOVERY_REQUIRED", "SERVICE_ROOT_UNAVAILABLE",
                                    "The provider service root is unavailable: " + getattr(error, "code", "")) from None
            run = RenodeRun(provider=self.provider, admission=admission, staging_root=self.staging_root,
                            runtime_root=self.runtime_root, intent=TerminalIntent(),
                            child_registry=self.register_child, quarantine=self.quarantine_handle)
            driver = RunDriver(self, run, service, root)
            self._record_fresh(admission, lineage, verified[1])
            self.router.contexts[admission.run_id] = run
            task = BackendTask(driver.execute)
            driver.task = task
            self.task = task
            return task

    # -- fresh-run policy (STV-T009) -----------------------------------------------------

    def record_refusal(self, run_id, code, reason):
        """Retain a bounded, path-free refusal reason (the generic dispatch keeps only a generic code)."""
        with self._lock:
            if run_id not in self.refusals and len(self.refusals) >= REFUSAL_LIMIT:
                self.refusals.pop(next(iter(self.refusals)))
            self.refusals[run_id] = {"code": code, "reason": reason}

    def _problem(self, run_id, code, reason, message):
        self.record_refusal(run_id, code, reason)
        return Problem(code, message, 409)

    def quarantine_handle(self, run_id, child, reason="CHILD_REGISTRATION_FAILED"):
        """Keep a refused handle: never signalled, adopted or released by its run (reviews T9R2-02, T10-03).

        `reason` is the registration refusal. Only a `CHILD_REGISTRATION_FAILED` handle (this run's own new
        child) may later be closed by host maintenance, after an observed exit; a reused or already-bound
        handle may be another run's original child and is held as is. Fences the owner.
        """
        with self._lock:
            if run_id not in self.quarantine and len(self.quarantine) < QUARANTINE_LIMIT:
                self.quarantine[run_id] = {"child": child, "reason": reason}
            if self.fence is None:
                self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "CHILD_HANDLE_QUARANTINED")
            if run_id not in self.refusals:
                # A registry fault is not a fresh-run violation: ownership is unknown (fence code).
                self.record_refusal(run_id, "RTL_OWNER_RECOVERY_REQUIRED", reason)

    def release_quarantined_exited(self):
        """Host maintenance: close quarantined handles only once observed exited; never sends a signal.

        Returns `{runId: state}`: `closed-after-exit` for closed handles, `held-refused` for a handle refused
        as reused or already bound (possibly another run's; never touched), otherwise the observed state.
        Does not lift the fence or settle any claim.
        """
        with self._lock:
            items = list(self.quarantine.items())
        result = {}
        for run_id, entry in items:
            if entry["reason"] != "CHILD_REGISTRATION_FAILED":
                result[run_id] = "held-refused"
                continue
            child = entry["child"]
            try:
                state = child.observe()
                if state == "exited":
                    # OwnedChild.stop on an exited child closes its pidfd and reaps; no signal is sent.
                    state = "closed-after-exit" if child.stop(deadline=0) == "released" else "unknown"
            except Exception:
                state = "unknown"
            if state == "closed-after-exit":
                with self._lock:
                    self.quarantine.pop(run_id, None)
            result[run_id] = state
        return result

    def _refused(self, run_id, error):
        self.record_refusal(run_id, error.code, error.reason)
        return Problem(error.code, "The native owner refused a non-fresh run before any acquisition: "
                       + error.reason, 409)

    def admit_fresh(self, admission, verified):
        """Refuse any dispatch that is not a new execution; returns the rerun lineage or None.

        `verified` is `request_lineage(root, admission)`, computed before the lock. Called under the
        owner lock before any service, staging or process acquisition; only identity checks run here.
        """
        run_id, operation_id = admission.run_id, admission.operation_id
        if len(self.fresh) >= FRESH_RECORD_LIMIT:
            raise FreshRunRefusal(FRESH_RUN_CODE, RECORD_FULL)
        if run_id in self.fresh or run_id in self.outcomes:
            raise FreshRunRefusal(FRESH_RUN_CODE, "RUN_ID_REUSED")
        if operation_id in self._operations:
            raise FreshRunRefusal(FRESH_RUN_CODE, "START_OPERATION_REUSED")
        lineage = verified[0]
        if lineage is None:
            return None
        source = lineage["sourceRunId"]
        if (source == run_id or lineage["parentSnapshotId"] == admission.snapshot_id
                or lineage["rerunOperationId"] == operation_id):
            raise FreshRunRefusal(FRESH_RUN_CODE, "RERUN_REUSES_SOURCE_IDENTITY")
        if source in self.router.contexts:
            raise FreshRunRefusal("RTL_OWNER_BUSY", "RERUN_SOURCE_ACTIVE")
        status = self.ledger.entries.get(source)
        if status is not None and status != "released":
            # The source's original child/claim was never proven released: never adopt or rerun over it.
            raise FreshRunRefusal("RTL_OWNER_RECOVERY_REQUIRED", "RERUN_SOURCE_OWNERSHIP_UNKNOWN")
        return lineage

    def _record_fresh(self, admission, lineage, request_digest=None):
        self._operations[admission.operation_id] = admission.run_id
        self.fresh[admission.run_id] = {
            "operationId": admission.operation_id, "snapshotId": admission.snapshot_id,
            "requestDigest": request_digest,
            "sourceRunId": None if lineage is None else lineage["sourceRunId"],
            "parentSnapshotId": None if lineage is None else lineage["parentSnapshotId"],
            "permitDigest": None, "childReference": None}

    def register_permit(self, run_id, permit):
        """Bind one newly issued single-use permit to its run; any reuse refuses before the start."""
        with self._lock:
            entry = self.fresh.get(run_id)
            identity = getattr(permit, "permit_id", None)
            approval = getattr(permit, "approval_reference", None)
            try:
                value = permit.digest
            except AttributeError:
                value = None
            if entry is None or entry["permitDigest"] is not None:
                raise FreshRunRefusal(FRESH_RUN_CODE, "PERMIT_ALREADY_BOUND")
            if (type(identity) is not str or type(approval) is not str or type(value) is not str
                    or identity in self._permit_ids or value in self._permit_digests
                    or approval in self._approvals
                    or not approval.startswith(APPROVAL_PREFIX + entry["operationId"] + ":")):
                raise FreshRunRefusal(FRESH_RUN_CODE, "PERMIT_REUSED")
            self._permit_ids.add(identity)
            self._permit_digests.add(value)
            self._approvals.add(approval)
            entry["permitDigest"] = value

    def register_child(self, run_id, child):
        """Bind the original child handle returned by this run's launch; a reused handle is refused.

        A refused handle may belong to another run, so the caller must neither stop nor release it:
        ownership becomes unknown and this owner is fenced until explicit host maintenance.
        """
        with self._lock:
            entry = self.fresh.get(run_id)
            reference = getattr(child, "reference", None)
            reason = None
            if entry is None or entry["childReference"] is not None:
                reason = "CHILD_ALREADY_BOUND"
            # The public OwnedChild reference is a fresh random identity per original handle, so a
            # reused handle necessarily repeats its reference. No strong reference is retained here.
            elif type(reference) is not str or not reference or reference in self._child_references:
                reason = "CHILD_HANDLE_REUSED"
            if reason is not None:
                self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", reason)
                self.record_refusal(run_id, FRESH_RUN_CODE, reason)
                raise FreshRunRefusal(FRESH_RUN_CODE, reason)
            self._child_references.add(reference)
            entry["childReference"] = reference

    def record_attempt(self, run_id):
        """Durably count a claim before the public start that may create it."""
        with self._lock:
            self.ledger.set(run_id, "attempted")

    def release_run(self, run, *, released, claimed):
        """Settle the owner record; returns False when a claim could not be ruled out."""
        with self._lock:
            run_id = run.run_id
            if not claimed:
                try:
                    self.service.read(run_id)
                    exists = True
                except ExecutionInputError as error:
                    exists = error.code != "MPX-RUN-NOT-FOUND"
                if exists:
                    return False
                if run_id in self.ledger.entries:
                    self.ledger.discard(run_id)
                self.router.contexts.pop(run_id, None)
                return True
            if released:
                self.router.contexts.pop(run_id, None)
                status = "released"
            else:
                # Retain the original context and handles; fence every later activation.
                self.fence = ("RTL_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED")
                status = "unresolved"
            try:
                self.ledger.set(run_id, status)
            except InstallationError as error:
                self.fence = (error.code, error.reason)
            if len(self.outcomes) >= MAX_CLAIMS:
                self.outcomes.pop(next(iter(self.outcomes)))
            self.outcomes[run_id] = {"released": released, "status": status}
            return True

    def close(self):
        self.release_quarantined_exited()
        with self._lock:
            if self.task is not None and self.task.poll() is None:
                return False
            if self.router.contexts:
                return False  # original handles stay retained; the root lock stays held
            if self.service is not None:
                try:
                    self.service.close()
                except ExecutionInputError:
                    return False
            self.closed = True
            return True

    def describe(self):
        """Bounded path-free owner facts for diagnostics and tests."""
        with self._lock:
            return {"ownerId": self.owner_id, "fence": None if self.fence is None else list(self.fence),
                    "claims": None if self.ledger is None else dict(self.ledger.entries),
                    "activeRuns": sorted(self.router.contexts), "closed": self.closed,
                    "freshRuns": {run_id: dict(entry) for run_id, entry in self.fresh.items()},
                    "refusals": {run_id: dict(entry) for run_id, entry in self.refusals.items()},
                    "quarantine": {run_id: {"childReference": getattr(entry["child"], "reference", None),
                                            "reason": entry["reason"]}
                                   for run_id, entry in self.quarantine.items()}}

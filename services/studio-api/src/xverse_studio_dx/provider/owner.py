"""Per-launch dev owner: one public Maestro service over this launch's runtime root (design.md 7.7).

contracts/runtime-roots.md section 3 and debug-session.md section 10.1. The runtime root `<RR>` was
created and locked at enrollment by this launcher only, so the service root never holds a predecessor's
claim and no recovery or retirement API is used. The owner counts the claims it attempted in its own
ledger (`<RR>/owner-claims.json`, beside the service root): at most 128 per root (the SDK limit), the
129th is refused before the SDK with `RTL_DEV_RUN_ROOT_FULL` (remedy: restart the launcher; a new root is
used). An unresolved claim, a lost backend task or a failed socket witness latches a fence
(`RTL_DEV_OWNER_RECOVERY_REQUIRED`) for the rest of this launch.
"""

from __future__ import annotations

from pathlib import Path
import threading
import time

from xverse.maestro.execution import ExecutionInputError, PublicExecutionService
from xverse_studio.providers.backend_task import BackendTask
from xverse_studio.providers.renode_verilator.execution import TerminalIntent
from xverse_studio.providers.renode_verilator.installation import InstallationError, read_file, strict_json
from xverse_studio.security.managed_io import SafeIOError, atomic_write
from xverse_studio.storage.core import Problem, canonical

from .session import CLEANUP_SECONDS, DevRun, DevRunDriver

PROVIDER_ID = "renode.verilator.dev"
MAX_CLAIMS = 128
MAX_RUNTIME_SECONDS = 3600
LEDGER_SCHEMA = "xverse.rtl-dev-owner-claims/1.0"
LEDGER_LIMIT = 64 * 1024
CLAIM_STATES = ("attempted", "released", "unresolved")
RESTART_REMEDY = "Restart the launcher; a new runtime root is used."


class DevClaimLedger:
    """Owner-written durable record of the claims this launch attempted in its service root."""

    def __init__(self, data_root: Path, path: Path):
        self.data_root = Path(data_root)
        self.path = Path(path)
        self.entries: dict[str, str] = {}
        self._load()

    def _load(self):
        try:
            data, _size, _value = read_file(self.path, LEDGER_LIMIT, "OWNER_RECORD")
        except InstallationError as error:
            if error.reason == "OWNER_RECORD_MISSING":
                return
            raise InstallationError("RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID") from None
        try:
            value = strict_json(data, LEDGER_LIMIT, "OWNER_RECORD")
            if (type(value) is not dict or set(value) != {"schemaVersion", "providerId", "claims"}
                    or value["schemaVersion"] != LEDGER_SCHEMA or value["providerId"] != PROVIDER_ID
                    or type(value["claims"]) is not list or len(value["claims"]) > MAX_CLAIMS):
                raise ValueError()
            for item in value["claims"]:
                if (type(item) is not dict or set(item) != {"runId", "status"} or type(item["runId"]) is not str
                        or not item["runId"] or item["status"] not in CLAIM_STATES or item["runId"] in self.entries):
                    raise ValueError()
                self.entries[item["runId"]] = item["status"]
        except (InstallationError, ValueError, TypeError):
            self.entries = {}
            raise InstallationError("RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_INVALID") from None

    def count(self) -> int:
        return len(self.entries)

    def _write(self, entries):
        payload = {"schemaVersion": LEDGER_SCHEMA, "providerId": PROVIDER_ID,
                   "claims": [{"runId": key, "status": value} for key, value in entries.items()]}
        try:
            atomic_write(self.data_root, self.path, canonical(payload).encode())
        except (SafeIOError, OSError):
            raise InstallationError("RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_RECORD_WRITE_FAILED") from None
        self.entries = entries

    def set(self, run_id: str, status: str):
        entries = dict(self.entries)
        if run_id not in entries and len(entries) >= MAX_CLAIMS:
            raise InstallationError("RTL_DEV_RUN_ROOT_FULL", "CLAIM_CAPACITY_EXHAUSTED")
        entries[run_id] = status
        self._write(entries)

    def discard(self, run_id: str):
        if run_id in self.entries:
            entries = dict(self.entries)
            entries.pop(run_id)
            self._write(entries)


class DevRuntimeRouter:
    """The single public runtime provider registered in this launch's service (same contract as formal)."""

    provider_id = PROVIDER_ID

    def __init__(self, inputs):
        self.inputs = inputs
        self.implementation_digest = inputs.implementation_digest
        self.contexts: dict[str, DevRun] = {}

    def context(self, run_id):
        try:
            return self.contexts[run_id]
        except KeyError:
            raise ExecutionInputError("RTL_DEV_ORIGINAL_CONTEXT_UNAVAILABLE") from None

    @property
    def installation_digest(self):
        if len(self.contexts) != 1:
            raise ExecutionInputError("RTL_DEV_ORIGINAL_CONTEXT_UNAVAILABLE")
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


class DevOwner:
    """Owner seam of `adapter.RenodeVerilatorDevProvider`; construction never raises (it fences)."""

    def __init__(self, provider, root):
        self.provider = provider
        self.root = root
        self.data_root = Path(provider.data_root)
        self.runtime_root = Path(root.path)
        self.service_root = Path(root.service_root)
        self.staging_root = Path(root.staging_root)
        self.owner_generation = provider.launcher_instance_id
        self.router = DevRuntimeRouter(provider.inputs)
        self.service = None
        self.task = None
        self.driver = None
        self.closed = False
        self.fence = None
        self.outcomes = {}
        self.pending_admission_id = None
        self._lock = threading.RLock()
        try:
            self.ledger = DevClaimLedger(self.data_root, root.ledger_path)
        except InstallationError as error:
            self.ledger = None
            self.fence = (error.code, error.reason)
            return
        if any(status != "released" for status in self.ledger.entries.values()):
            self.fence = ("RTL_DEV_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED")

    # -- state --------------------------------------------------------------------------------------

    @property
    def state(self) -> str:
        with self._lock:
            self._check_task()
            return "fenced" if self.fence is not None else "available"

    @property
    def code(self):
        with self._lock:
            return None if self.fence is None else self.fence[0]

    @property
    def active_run_id(self):
        with self._lock:
            if self.task is not None and self.task.poll() is None and self.driver is not None:
                return self.driver.run.run_id
            return None

    def _check_task(self):
        if self.router.contexts and (self.task is None or self.task.poll() is not None):
            # The backend task ended with an unsettled original context: never adopted again.
            self.fence = self.fence or ("RTL_DEV_OWNER_RECOVERY_REQUIRED", "BACKEND_TASK_LOST")

    def assert_available(self):
        with self._lock:
            if self.fence is not None:
                raise InstallationError(*self.fence)
            if self.closed:
                raise InstallationError("RTL_DEV_OWNER_RECOVERY_REQUIRED", "OWNER_CLOSED")
            self._check_task()
            if self.fence is not None:
                raise InstallationError(*self.fence)

    def claims_used(self) -> int:
        with self._lock:
            return self.ledger.count() if self.ledger is not None else MAX_CLAIMS

    def capacity(self) -> dict:
        used = self.claims_used()
        return {"runtimeRootName": self.root.name, "used": used, "remaining": max(0, MAX_CLAIMS - used),
                "maximum": MAX_CLAIMS}

    # -- service ------------------------------------------------------------------------------------

    def _service_instance(self, host):
        if self.service is None:
            self.service = PublicExecutionService(self.service_root, host, (self.router,),
                                                  max_runtime_seconds=MAX_RUNTIME_SECONDS,
                                                  cleanup_budget_seconds=CLEANUP_SECONDS, recovery_bindings=())
        elif self.service.host != host:
            raise InstallationError("RTL_DEV_INSTALLATION_CHANGED", "INSPECTION_HOST_CHANGED")
        return self.service

    def prepare_task(self, root, admission) -> BackendTask:
        """The BackendTask for one admitted run; refusals happen before any acquisition."""
        root = Path(root)
        with self._lock:
            try:
                self.assert_available()
            except InstallationError as error:
                raise Problem(error.code, "The developer owner cannot admit a session: " + error.reason
                              + ". " + RESTART_REMEDY, 409) from None
            if self.task is not None and self.task.poll() is None:
                raise Problem("RTL_DEV_OWNER_BUSY", "One developer session is already active.", 409)
            if admission.run_id in self.ledger.entries or admission.run_id in self.router.contexts:
                raise Problem("RTL_DEV_OWNER_BUSY", "This run was already dispatched to the developer owner.", 409)
            if self.ledger.count() >= MAX_CLAIMS:
                raise Problem("RTL_DEV_RUN_ROOT_FULL", "This launch's runtime root holds 128 claims. "
                              + RESTART_REMEDY, 409)
            if root.name != admission.run_id:
                raise Problem("RTL_DEV_SOURCE_CHANGED", "The run directory does not match its admission.", 409)
            try:
                service = self._service_instance(admission.preparation.host)
            except (InstallationError, ExecutionInputError) as error:
                raise Problem("RTL_DEV_OWNER_RECOVERY_REQUIRED", "The runtime root's service is unavailable: "
                              + getattr(error, "code", "") + ". " + RESTART_REMEDY, 409) from None
            run = DevRun(provider=self.provider, admission=admission, runtime_root=self.runtime_root,
                         staging_root=self.staging_root, intent=TerminalIntent())
            driver = DevRunDriver(self, run, service, root)
            self.router.contexts[admission.run_id] = run
            task = BackendTask(driver.execute)
            driver.task = task
            self.task, self.driver = task, driver
            self.pending_admission_id = admission.firmware_admission_id
            return task

    def record_attempt(self, run_id):
        with self._lock:
            self.ledger.set(run_id, "attempted")

    def release_run(self, run, *, released, claimed) -> bool:
        with self._lock:
            run_id = run.run_id
            self.pending_admission_id = None
            if not claimed:
                try:
                    self.service.read(run_id)
                    exists = True
                except ExecutionInputError as error:
                    exists = error.code != "MPX-RUN-NOT-FOUND"
                except AttributeError:
                    exists = False
                if exists:
                    return False
                try:
                    self.ledger.discard(run_id)
                except InstallationError as error:
                    self.fence = (error.code, error.reason)
                self.router.contexts.pop(run_id, None)
                return True
            if released:
                self.router.contexts.pop(run_id, None)
                status = "released"
            else:
                self.fence = ("RTL_DEV_OWNER_RECOVERY_REQUIRED", "RUN_OWNERSHIP_UNRESOLVED")
                status = "unresolved"
            try:
                self.ledger.set(run_id, status)
            except InstallationError as error:
                self.fence = (error.code, error.reason)
            if len(self.outcomes) >= MAX_CLAIMS:
                self.outcomes.pop(next(iter(self.outcomes)))
            self.outcomes[run_id] = {"released": released, "status": status}
            return True

    def live_state(self, run_id):
        with self._lock:
            run = self.router.contexts.get(run_id)
            driver = self.driver
        if run is None:
            if driver is not None and driver.run.run_id == run_id and driver.run.settled is not None:
                run = driver.run
            else:
                return None
        stop_reason = run.stop_reason
        if stop_reason is None:
            reason, _operation, _selected, _deadline = run.intent.snapshot()
            stop_reason = reason if reason in ("user-stop", "user-cancel", "run-completed", "wall-timeout",
                                               "debugger-detached", "attach-timeout", "lease-expired",
                                               "unexpected-exit", "result-invalid") else None
        failed = run.failure is not None and run.ready_at is None and run.failure != "DX_CANCELLED"
        return run.live(self.owner_generation, failed=failed, stop_reason=stop_reason)

    def close(self) -> bool:
        """Idempotent: cancel an active session (`user-cancel`), wait for its cleanup, close the service."""
        with self._lock:
            task, driver = self.task, self.driver
        if task is not None and task.poll() is None and driver is not None:
            driver.owner_cancel()
            try:
                task.wait(timeout=CLEANUP_SECONDS + 5)
            except TimeoutError:
                pass
        with self._lock:
            if self.task is not None and self.task.poll() is None:
                return False
            if self.router.contexts:
                return False
            if self.service is not None:
                try:
                    self.service.close()
                except ExecutionInputError:
                    return False
            self.closed = True
            return True

    def describe(self) -> dict:
        with self._lock:
            return {"fence": None if self.fence is None else list(self.fence),
                    "claims": None if self.ledger is None else dict(self.ledger.entries),
                    "activeRuns": sorted(self.router.contexts), "closed": self.closed,
                    "checkedAt": time.time()}

"""Host-enrolled `renode.verilator` M55/APB3 reference provider (platform 024).

Only the native launcher enrolls it, from three operator-selected paths. Project, import and
browser content can neither select nor replace its bundle, runtime or trust record.

Enrollment, identity and the bounded inventory/original-member reads live here. A successful
enrollment is installed as the `adapter.RenodeVerilatorProvider` binding (descriptor, finite public
preparation and dispatch admission). A build without `adapter.py` instead installs an explicitly
unavailable binding that still carries the frozen `enrollment` for read-only inspection; it
advertises no operation and cannot be dispatched.
"""

from __future__ import annotations

import sys

PROVIDER_ID = "renode.verilator"
ADAPTER_PENDING = "RTL_PROVIDER_ADAPTER_UNAVAILABLE"


def installed_binding(enrollment):
    """Return the installed-provider mapping value for an already verified enrollment."""
    from xverse_studio.providers.descriptors import UnavailableProvider

    try:
        from .adapter import RenodeVerilatorProvider
    except ModuleNotFoundError as error:
        if error.name != __name__ + ".adapter":
            raise
        binding = UnavailableProvider(PROVIDER_ID, ADAPTER_PENDING)
        # The generic unavailable message says enrollment failed; state the actual condition.
        binding._description["blockedReasons"][0]["message"] = (
            "The reference bundle is enrolled and inspectable, but this Studio build has no "
            "admitted renode.verilator execution adapter. Execution remains unavailable.")
        binding.enrollment = enrollment
        return binding
    return RenodeVerilatorProvider(enrollment)


def install_from_launcher(anchor, *, renode_root, bundle_root, trust_record, report=None):
    """Enroll explicitly selected host inputs; failures leave authoring available."""
    from xverse_studio.providers.descriptors import UnavailableProvider
    from .enrollment import enroll
    from .installation import InstallationError

    report = report or (lambda message: print(message, file=sys.stderr))
    try:
        enrollment = enroll(anchor, renode_root=renode_root, bundle_root=bundle_root, trust_record=trust_record)
    except InstallationError as error:
        # Stable path-free reason token for the local operator; the descriptor keeps the code.
        report(f"{PROVIDER_ID} enrollment refused: {error.code} ({error.reason})")
        return UnavailableProvider(PROVIDER_ID, error.code)
    except Exception:
        report(f"{PROVIDER_ID} enrollment failed: RTL_INSTALLATION_UNAVAILABLE")
        return UnavailableProvider(PROVIDER_ID, "RTL_INSTALLATION_UNAVAILABLE")
    report(f"{PROVIDER_ID} enrolled: installationDigest {enrollment.installation_digest}")
    return installed_binding(enrollment)

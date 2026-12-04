"""Reproduce the installed 024 identity in the checkout supplied as cwd."""
import json
import subprocess

from xverse_studio.providers.renode_verilator import installation


assert not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"])
revision = installation.installed_platform_revision()
pins = installation.implementation_files()
preimage = installation.implementation_preimage(revision, pins)
print(json.dumps({
    "gitHead": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "platformRevision": revision,
    "implementationDigest": installation.object_digest(preimage),
    "providerId": installation.PROVIDER_ID,
    "providerVersion": installation.PROVIDER_VERSION,
    "files": pins,
}, sort_keys=True, indent=2))

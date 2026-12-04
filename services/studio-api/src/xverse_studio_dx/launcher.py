"""DX launcher `xverse-studio-dx` (design.md 7.2).

Parses only DX options and hands every other argument unchanged to the unchanged `xverse-studio`
launcher (`xverse_studio.host.launcher.main`). For the duration of that call it replaces two module
attributes in-process (CN-01, CN-02): `xverse_studio.api.app.create_app` by `dx_create_app` (dev lane,
DX router, local client) and `uvicorn.run` (as reached through the launcher module) by `dx_uvicorn_run`
(10 s graceful timeout, `dx_close` before Studio's data-root lock is released).

Signals (design.md 7.2; successor r2, review X4-01/X4-02): DX's handlers are installed first thing in
`main` and never raise while the launcher is not serving; they only record. SIGHUP is a graceful stop
(replayed into uvicorn as SIGTERM while serving). A signal recorded before the pre-serve check prevents serving;
one recorded after it (while uvicorn builds its config/server) is handed to uvicorn as soon as uvicorn's
handlers are installed, so uvicorn stops right after start-up (review X4R2-01). After serving, `dx_close` runs
first, then the recorded signal becomes `DxShutdown` from ordinary code (exit 0 for SIGTERM/SIGHUP, 130
for SIGINT). During `dx_close` SIGTERM and SIGHUP are deferred and counted; only a Ctrl+C that is the
third overall raises `KeyboardInterrupt` and abandons the remaining steps. `dx_close` is idempotent and
is also called from `main`'s outermost `finally`, so every exit path after `dx_create_app` (port-bind
failure, an exception in Studio's run mode such as EIO on a closed terminal, a signal before serving)
stops the issuer, purges the CLI sessions, closes the dev owner and releases the dev runtime root.

The offline maintenance modes `--dx-prune-runtime-roots plan|apply` (runtime-roots.md section 5) and
`--dx-settle-dead-dev-runs plan|apply` (section 7) run DX code only, with the data-root owner lock held
through Studio's `prepare_root`/`own_root`; Studio's `main()` is not called.
"""

from __future__ import annotations

import argparse
import contextlib
import os
from pathlib import Path
import secrets
import signal
import sys

STUDIO_OPTIONS = ("--data-dir", "--port", "--static-dir", "--autoverse-root", "--autoverse-native-bridge",
                  "--renode-root", "--rtl-reference-bundle", "--rtl-trust-record", "--backup", "--backup-full",
                  "--restore-from", "--migrate-from", "--migration-backup", "-h", "--help")
DX_VALUE_OPTIONS = ("--dx-renode-root", "--dx-hdk", "--dx-hdk-trust", "--dx-policy", "--local-client-dir",
                    "--dx-prune-runtime-roots", "--dx-prune-fingerprint", "--dx-settle-dead-dev-runs",
                    "--dx-settle-fingerprint")
DX_FLAG_OPTIONS = ("--local-client", "--formal-disposable-root")
DX_OPTIONS = DX_VALUE_OPTIONS + DX_FLAG_OPTIONS
FORMAL_TRIO = ("--renode-root", "--rtl-reference-bundle", "--rtl-trust-record")
MAINTENANCE = ("--backup", "--backup-full", "--restore-from", "--migrate-from")
DEV_OPTIONS = ("dx_renode_root", "dx_hdk", "dx_hdk_trust", "dx_policy")

MSG_DEV_TOGETHER = "--dx-renode-root, --dx-hdk, --dx-hdk-trust and --dx-policy must be selected together."
MSG_CLIENT_DIR = "--local-client-dir must be a private 0700 directory outside the data root."
MSG_CLIENT_DIR_REQUIRES = "--local-client-dir requires --local-client."
MSG_DISPOSABLE_TRIO = "--formal-disposable-root requires --renode-root, --rtl-reference-bundle and --rtl-trust-record."
MSG_DISPOSABLE_CLIENT = "--formal-disposable-root requires --local-client."
MSG_DISPOSABLE_CLAIMS = "--formal-disposable-root requires a data root without formal claims."
MSG_MAINTENANCE = "DX options cannot be combined with backup, restore or migration."
HELP = """xverse-studio-dx options (all other options are passed unchanged to xverse-studio; spell every option in full):
  --dx-renode-root DIR      pinned Renode 1.17.0 portable root for the developer lane
  --dx-hdk DIR              virtual HDK release directory
  --dx-hdk-trust FILE       operator HDK trust record outside the HDK
  --dx-policy FILE          developer policy (xverse.dx-policy/1.0)
  --local-client            write a local client credential for xverse-dx
  --local-client-dir DIR    private 0700 credential directory outside the data root
  --formal-disposable-root  designate a data root without formal claims for xverse-dx test
  --dx-prune-runtime-roots {plan,apply} [--dx-prune-fingerprint FP]   offline: prune old dev runtime roots
  --dx-settle-dead-dev-runs {plan,apply} [--dx-settle-fingerprint FP] offline: settle stranded dev runs
"""


class DxShutdown(BaseException):
    """DX-internal signal exception (SIGINT/SIGTERM after uvicorn re-raised them)."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def say(message: str) -> None:
    """DX writes only to stderr; a closed terminal (EIO/EPIPE) is ignored."""
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def dx_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="xverse-studio-dx", add_help=False, allow_abbrev=False)
    for name in ("--dx-renode-root", "--dx-hdk", "--dx-hdk-trust", "--dx-policy", "--local-client-dir"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--local-client", action="store_true")
    parser.add_argument("--formal-disposable-root", action="store_true")
    parser.add_argument("--dx-prune-runtime-roots", choices=("plan", "apply"))
    parser.add_argument("--dx-prune-fingerprint")
    parser.add_argument("--dx-settle-dead-dev-runs", choices=("plan", "apply"))
    parser.add_argument("--dx-settle-fingerprint")
    return parser


def split_arguments(argv: list[str]) -> tuple[list[str], list[str]]:
    """Step 1: remove every DX option (`--name` or `--name=value`) with its value; keep the rest in order."""
    dx, rest, index = [], [], 0
    while index < len(argv):
        token = argv[index]
        if token == "--":
            rest.extend(argv[index:])
            break
        name = token.split("=", 1)[0] if token.startswith("--") else token
        if name in DX_OPTIONS:
            dx.append(token)
            if name in DX_VALUE_OPTIONS and "=" not in token and index + 1 < len(argv):
                dx.append(argv[index + 1])
                index += 1
        else:
            rest.append(token)
        index += 1
    return dx, rest


def abbreviation(rest: list[str]) -> tuple[str, list[str]] | None:
    """Step 2: the first remaining `--x` whose name is a strict prefix of a Studio or DX long option."""
    longs = [name for name in STUDIO_OPTIONS + DX_OPTIONS if name.startswith("--")]
    for token in rest:
        if token == "--":
            return None
        if not token.startswith("--"):
            continue
        name = token.split("=", 1)[0]
        if name in longs:
            continue
        matches = sorted(option for option in longs if option.startswith(name) and option != name)
        if matches:
            return token, matches
    return None


def has_option(rest: list[str], option: str) -> bool:
    return any(token == option or token.startswith(option + "=") for token in rest)


MSG_PRUNE_POLICY = "--dx-prune-runtime-roots requires --dx-policy."
MSG_PRUNE_APPLY = "--dx-prune-runtime-roots apply requires --dx-prune-fingerprint."
MSG_PRUNE_FINGERPRINT = "--dx-prune-fingerprint requires --dx-prune-runtime-roots apply."
MSG_PRUNE_ONLY = "--dx-prune-runtime-roots accepts only --data-dir, --dx-policy and --dx-prune-fingerprint."
MSG_SETTLE_APPLY = "--dx-settle-dead-dev-runs apply requires --dx-settle-fingerprint."
MSG_SETTLE_FINGERPRINT = "--dx-settle-fingerprint requires --dx-settle-dead-dev-runs apply."
MSG_SETTLE_ONLY = "--dx-settle-dead-dev-runs accepts only --data-dir and --dx-settle-fingerprint."
MSG_ONE_MODE = "Choose one DX maintenance mode."
IN_USE_PRUNE = "DX_ROOT_IN_USE: stop Studio before pruning runtime roots."
IN_USE_SETTLE = "DX_ROOT_IN_USE: stop Studio before running DX maintenance."


def _only_data_dir(rest: list[str]) -> bool:
    index = 0
    while index < len(rest):
        token = rest[index]
        if token == "--data-dir":
            index += 2
            continue
        if token.startswith("--data-dir="):
            index += 1
            continue
        return False
    return True


def offline_mode(parser, options, dx_tokens, rest):
    """None, or the selected offline mode after the design.md 7.2 option rules (parser.error on misuse)."""
    prune, settle = options.dx_prune_runtime_roots, options.dx_settle_dead_dev_runs
    if prune and settle:
        parser.error(MSG_ONE_MODE)
    if options.dx_prune_fingerprint and prune != "apply":
        parser.error(MSG_PRUNE_FINGERPRINT)
    if options.dx_settle_fingerprint and settle != "apply":
        parser.error(MSG_SETTLE_FINGERPRINT)
    names = {token.split("=", 1)[0] for token in dx_tokens if token.startswith("--")}
    if prune:
        if names - {"--dx-prune-runtime-roots", "--dx-policy", "--dx-prune-fingerprint"} or not _only_data_dir(rest):
            parser.error(MSG_PRUNE_ONLY)
        if options.dx_policy is None:
            parser.error(MSG_PRUNE_POLICY)
        if prune == "apply" and not options.dx_prune_fingerprint:
            parser.error(MSG_PRUNE_APPLY)
        return "prune"
    if settle:
        if names - {"--dx-settle-dead-dev-runs", "--dx-settle-fingerprint"} or not _only_data_dir(rest):
            parser.error(MSG_SETTLE_ONLY)
        if settle == "apply" and not options.dx_settle_fingerprint:
            parser.error(MSG_SETTLE_APPLY)
        return "settle"
    return None


def run_offline(mode, options, rest) -> int:
    """Offline maintenance with the data-root owner lock held (Studio's prepare_root/own_root)."""
    import json as json_module
    import sqlite3

    from xverse_studio.host.launcher import default_root
    from xverse_studio.host.ownership import RootOwnedError, RootUnsafeError, own_root, prepare_root

    data = None
    for index, token in enumerate(rest):
        if token == "--data-dir" and index + 1 < len(rest):
            data = rest[index + 1]
        elif token.startswith("--data-dir="):
            data = token.split("=", 1)[1]
    root = Path(data).expanduser().absolute() if data else Path(default_root())
    in_use = IN_USE_PRUNE if mode == "prune" else IN_USE_SETTLE
    try:
        with prepare_root(root) as prepared, own_root(prepared):
            if mode == "prune":
                from xverse_studio_dx.provider.policy import load_policy
                from xverse_studio_dx.provider.roots import inventory, prune, prune_plan
                from xverse_studio.providers.renode_verilator.installation import InstallationError

                try:
                    keep = load_policy(options.dx_policy, os.geteuid()).runtime_roots_keep
                except InstallationError as error:
                    say(f"{error.code}: the developer policy cannot be used for pruning.")
                    return 4
                if options.dx_prune_runtime_roots == "plan":
                    result, code = prune_plan(inventory(root, keep), keep), 0
                else:
                    code, result = prune(root, keep, options.dx_prune_fingerprint)
            else:
                from xverse_studio_dx.provider.roots import settle, settle_plan

                if options.dx_settle_dead_dev_runs == "plan":
                    result, code = settle_plan(root), 0
                else:
                    code, result = settle(root, options.dx_settle_fingerprint)
    except RootOwnedError:
        say(in_use)
        return 4
    except RootUnsafeError as error:
        say(f"{error}: use a private local data directory without links.")
        return 4
    except (OSError, ValueError, sqlite3.Error) as error:
        # Review X6-09: a documented exit 4 with a CODE line instead of a traceback.
        failed = "DX_PRUNE_FAILED" if mode == "prune" else "DX_SETTLE_FAILED"
        say(f"{failed}: {type(error).__name__} while reading the data root before any change; nothing was "
            "changed.")
        return 4
    if "code" in result:
        messages = {"DX_PRUNE_PLAN_STALE": "the runtime roots changed since the plan; plan again.",
                    "DX_SETTLE_PLAN_STALE": "the dev runs changed since the plan; plan again.",
                    "DX_SETTLE_FAILED": "the settlement transaction failed; nothing was settled.",
                    "DX_PRUNE_FAILED": {"PRUNED_HISTORY_INVALID": "dx/pruned-roots.json is unreadable; repair or "
                                        "move it aside, then plan again (it is never overwritten).",
                                        "LEFTOVER_REMOVAL_FAILED": "a leftover *.pruning-* entry could not be "
                                        "removed."}.get(result.get("reason"), "refused.")}
        say(f"{result['code']}: {messages.get(result['code'], 'refused.')}")
        return code
    note = result.pop("_note", None)
    print(json_module.dumps(result, sort_keys=True), flush=True)
    if note == "PRUNED_HISTORY_WRITE_FAILED":
        say("DX_PRUNE_FAILED: the roots listed as removed on stdout were removed, but dx/pruned-roots.json could "
            "not be updated; their history entries are missing.")
        return code
    if code == 4:
        say("DX_PRUNE_FAILED: some removable roots could not be removed." if mode == "prune"
            else "DX_SETTLE_FAILED: some settleable runs could not be settled.")
    return code


def parse(argv: list[str]):
    parser = dx_parser()
    dx_tokens, rest = split_arguments(argv)
    options = parser.parse_args(dx_tokens)
    found = abbreviation(rest)
    if found:
        parser.error(f"abbreviated option '{found[0]}' is not accepted; use the full name "
                     f"(matches: {', '.join(found[1])}).")
    any_dx = bool(dx_tokens)
    if any_dx and any(has_option(rest, option) for option in MAINTENANCE):
        parser.error(MSG_MAINTENANCE)
    options.offline_mode = offline_mode(parser, options, dx_tokens, rest)
    if options.offline_mode:
        return parser, options, rest
    dev = [getattr(options, name) is not None for name in DEV_OPTIONS]
    if any(dev) and not all(dev):
        parser.error(MSG_DEV_TOGETHER)
    if options.local_client_dir is not None and not options.local_client:
        parser.error(MSG_CLIENT_DIR_REQUIRES)
    if options.local_client_dir is not None and not options.local_client_dir.is_absolute():
        parser.error(MSG_CLIENT_DIR)
    if options.formal_disposable_root:
        if not all(has_option(rest, option) for option in FORMAL_TRIO):
            parser.error(MSG_DISPOSABLE_TRIO)
        if not options.local_client:
            parser.error(MSG_DISPOSABLE_CLIENT)
    return parser, options, rest


class Launch:
    """State of one launcher run: the injected callables and what `dx_close` must close."""

    def __init__(self, parser, options, rest):
        self.parser, self.options, self.rest = parser, options, rest
        self.launcher_instance_id = secrets.token_hex(16)
        self.dev_binding = None
        self.issuer = None
        self.original_create_app = None
        self.original_run = None
        self.interrupts = 0          # Ctrl+C presses overall (uvicorn's handler and DX's)
        self.signals = []            # signals recorded outside serving, before dx_close started
        self.deferred = []           # signals received while dx_close ran (counted, never acted on)
        self.server = None           # the uvicorn Server while its handlers are installed
        self.replaying = False       # uvicorn re-raises the signals it captured (already counted)
        self.closing = False
        self.closed = False

    def fail(self, message: str):
        say(f"xverse-studio-dx: error: {message}")
        raise SystemExit(2)

    # -- signals ----------------------------------------------------------------------------------

    def on_signal(self, signum, _frame):
        """DX's handler for SIGINT/SIGTERM/SIGHUP whenever uvicorn's handlers are not installed."""
        if signum == signal.SIGINT and not self.replaying:
            self.interrupts += 1
        if self.closing:
            self.deferred.append(signum)
            # Only a third Ctrl+C *during* the close abandons it; once closed nothing changes the exit
            # status any more (review X4R2-04).
            if signum == signal.SIGINT and self.interrupts >= 3 and not self.closed:
                raise KeyboardInterrupt
            return
        graceful = signal.SIGTERM if signum == signal.SIGHUP else signum
        server = self.server
        if server is not None:
            # uvicorn's handlers are being installed/removed around this instant: hand the stop to it.
            self.original_handle_exit(server, graceful, None)
            return
        self.signals.append(graceful)

    def on_hangup_while_serving(self, _signum, _frame):
        server = self.server
        if server is not None:
            self.original_handle_exit(server, signal.SIGTERM, None)
        else:
            self.on_signal(signal.SIGHUP, None)

    def install_signals(self):
        previous = {sig: signal.getsignal(sig) for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)}
        for sig in previous:
            signal.signal(sig, self.on_signal)
        return previous

    def raise_recorded(self):
        """After dx_close: the first recorded stop signal becomes DxShutdown from ordinary code."""
        if self.signals:
            raise DxShutdown(signal.SIGINT if signal.SIGINT in self.signals else self.signals[0])

    # -- injected Studio seams ------------------------------------------------------------------------

    def dx_create_app(self, root, **kwargs):
        from xverse_studio_dx.api import DxContext, formal_claims, install_dx
        from xverse_studio_dx.local_client import (LocalClientIssuer, default_credential_directory,
                                                   prepare_credential_directory)

        options = self.options
        root = Path(root)
        hosts = kwargs.get("allowed_hosts") or ["127.0.0.1:8765"]
        port = int(hosts[0].rsplit(":", 1)[1])
        prior = formal_claims(root)
        if options.formal_disposable_root and prior:
            self.fail(MSG_DISPOSABLE_CLAIMS)
        credential_dir = None
        if options.local_client:
            explicit = options.local_client_dir is not None
            credential_dir = prepare_credential_directory(
                options.local_client_dir if explicit else default_credential_directory(root), root, explicit=explicit)
            if credential_dir is None:
                self.fail(MSG_CLIENT_DIR)
        installed = kwargs.get("installed_providers")
        socket_base = None
        if options.dx_hdk is not None:
            from xverse_studio_dx.provider import PROVIDER_ID, install_from_launcher

            binding = install_from_launcher(root, renode_root=options.dx_renode_root, hdk_root=options.dx_hdk,
                                            hdk_trust=options.dx_hdk_trust, policy_path=options.dx_policy,
                                            launcher_instance_id=self.launcher_instance_id, report=say)
            self.dev_binding = binding
            if hasattr(binding, "launcher_instance_id"):
                self.launcher_instance_id = binding.launcher_instance_id
                socket_base = binding.socket_base
                say(f"DX: developer lane available (runtime root {binding.runtime_root.name})")
            else:
                say(f"DX: developer lane unavailable: {binding.descriptor()['blockedReasons'][0]['code']}")
            installed = {**(installed or {}), PROVIDER_ID: binding}
        app = self.original_create_app(root, **{**kwargs, "installed_providers": installed})
        if options.local_client:
            self.issuer = LocalClientIssuer(store=app.state.studio.store, data_root=root, credential_dir=credential_dir,
                                            port=port, launcher_instance_id=self.launcher_instance_id)
        install_dx(app, DxContext(self.dev_binding, self.issuer, options.formal_disposable_root, socket_base,
                                  self.launcher_instance_id, port, data_root=root,
                                  credential_directory=credential_dir, formal_prior_claims_at_launch=prior))
        if self.issuer is not None:
            self.issuer.start()
            say(f"DX: local client credential written to {credential_dir}/local-client.json")
        return app

    def dx_uvicorn_run(self, app, **kwargs):
        import uvicorn.server

        server_class = uvicorn.server.Server
        original_handle_exit = server_class.handle_exit
        original_capture = server_class.capture_signals
        launch = self
        self.original_handle_exit = original_handle_exit

        def handle_exit(server, sig, frame):
            # Count the Ctrl+C presses uvicorn captures (DX-internal wrapper; Studio code is untouched).
            if sig == signal.SIGINT:
                launch.interrupts += 1
            return original_handle_exit(server, sig, frame)

        @contextlib.contextmanager
        def capture_signals(server):
            launch.server = server
            try:
                with original_capture(server):
                    hangup = signal.signal(signal.SIGHUP, launch.on_hangup_while_serving)
                    try:
                        if launch.signals:
                            # Review X4R2-01: a stop recorded after the pre-serve check but before uvicorn's
                            # handlers existed is handed to uvicorn now (should_exit), so it never serves on.
                            original_handle_exit(server, launch.signals[0], None)
                        yield
                    finally:
                        signal.signal(signal.SIGHUP, hangup)
                        launch.server = None
                        launch.replaying = True
            finally:
                launch.server = None
                launch.replaying = False

        try:
            if self.signals:
                return None  # a stop was requested before serving: do not serve
            server_class.handle_exit = handle_exit
            server_class.capture_signals = capture_signals
            return self.original_run(app, **{**kwargs, "timeout_graceful_shutdown": 10})
        finally:
            server_class.handle_exit = original_handle_exit
            server_class.capture_signals = original_capture
            self.dx_close()
            self.raise_recorded()

    # -- close ----------------------------------------------------------------------------------------

    def dx_close(self):
        """Idempotent: dev owner close, runtime-root release, issuer stop; signals deferred meanwhile."""
        if self.closed or self.closing:
            return
        self.closing = True
        try:
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                try:
                    signal.signal(sig, self.on_signal)
                except ValueError:
                    pass  # not the main thread: the handlers installed by main stay active
            binding = self.dev_binding
            close = getattr(binding, "close_backend_owner", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    say("DX: developer owner close failed.")
            release = getattr(binding, "release_runtime_root", None)
            if callable(release):
                try:
                    release()
                except Exception:
                    say("DX: developer runtime root release failed.")
            if self.issuer is not None:
                try:
                    self.issuer.stop()
                except Exception:
                    say("DX: local client credential cleanup failed.")
            if binding is not None:
                say("DX: developer sessions closed.")
        finally:
            self.closed = True


def main(argv=None) -> int:
    """Console entry. A console invocation (argv None) keeps late stop signals ignored after a
    signal-driven exit so they cannot change the exit status; an in-process call restores handlers."""
    launch = Launch(None, None, None)
    previous = launch.install_signals()
    in_process = argv is not None
    argv = list(sys.argv[1:] if argv is None else argv)
    stopping = False
    saved_argv = sys.argv
    studio_app = studio_launcher = None
    try:
        parser, options, rest = parse(argv)
        launch.parser, launch.options, launch.rest = parser, options, rest
        if options.offline_mode:
            return run_offline(options.offline_mode, options, rest)
        if has_option(rest, "-h") or has_option(rest, "--help"):
            say(HELP.rstrip("\n"))
        import xverse_studio.api.app as studio_app
        import xverse_studio.host.launcher as studio_launcher

        launch.original_create_app = studio_app.create_app
        launch.original_run = studio_launcher.uvicorn.run
        studio_app.create_app = launch.dx_create_app
        studio_launcher.uvicorn.run = launch.dx_uvicorn_run
        sys.argv = ["xverse-studio", *rest]
        try:
            studio_launcher.main()
        finally:
            sys.argv = saved_argv
            studio_app.create_app = launch.original_create_app
            studio_launcher.uvicorn.run = launch.original_run
        launch.dx_close()
        launch.raise_recorded()
        return 0
    except DxShutdown as stop:
        stopping = True
        return 130 if stop.signum == signal.SIGINT else 0
    except KeyboardInterrupt:
        stopping = True
        return 130
    finally:
        launch.dx_close()  # idempotent fallback for every exit path after dx_create_app
        if launch.signals or launch.deferred:
            stopping = True
        for sig, handler in previous.items():
            try:
                if in_process or not stopping:
                    signal.signal(sig, handler)
                else:
                    signal.signal(sig, signal.SIG_IGN)
            except (ValueError, TypeError):
                pass


if __name__ == "__main__":
    raise SystemExit(main())

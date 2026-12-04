"""DX-T009 (successor r1 adds L-07 and L-11h, erratum E-28) live procedures L-01, L-12 (with the L-07 workspace preparation), L-16b and L-17 (platform 025 tasks.md
DX-T009, acceptance.md DX-AC01 b, DX-AC07, DX-AC12, DX-AC16b, DX-AC17) against real launchers, sessions and browsers.

Run from the Studio DX worktree root with the DX test environment sourced:
    python3 -I live.py <OUT> <procedure>...      procedures: l01-l16b, l07, l11h, l12, l17
Every step's command line (sanitized later), exit status, timing and JSON result is appended to <OUT>/steps.jsonl; each
procedure writes <OUT>/<procedure>.json with its checks (name, expected, observed, pass). Browser parts run the
Playwright procedure spec `browser.spec.ts` next to this file. No command supplied by an imported project is executed:
the only builds are the platform's own HDK sample workspace targets named by the procedure (L-12).
"""

import hashlib
import http.client
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent
STUDIO = Path(os.environ["STUDIO_DX_WT"])
BIN = STUDIO / ".venv" / "bin"
XDX = BIN / "xverse-dx"
ENV = {name: os.environ[name] for name in ("RENODE_ROOT", "DX_HDK", "DX_HDK_TRUST", "DX_BWRAP", "DX_SAMPLE_WORKSPACE",
                                           "RTL_BUNDLE", "RTL_TRUST_CANDIDATE", "TMPDIR")}
WORK = Path(ENV["TMPDIR"]) / ("dx-t011-live-" + secrets.token_hex(4))
GOOD = {"verdictWord": 0x600D600D, "irqCount": 1, "mailboxResult": 0x23456789, "stage": 8}
LAUNCHED = []


def H(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def record(entry):
    with open(OUT / "steps.jsonl", "a") as stream:
        stream.write(json.dumps({"at": now(), **entry}, sort_keys=True) + "\n")


class Checks:
    def __init__(self, name):
        self.name, self.items = name, []

    def check(self, label, expected, observed, passed=None):
        passed = (expected == observed) if passed is None else bool(passed)
        self.items.append({"check": label, "expected": expected, "observed": observed, "pass": passed})
        record({"procedure": self.name, "check": label, "pass": passed})
        return passed

    def save(self, extra=None):
        result = {"procedure": self.name, "pass": all(item["pass"] for item in self.items), "checks": self.items,
                  **(extra or {})}
        (OUT / f"{self.name}.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        return result


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


# DX-T010 step 0 (3) (E-33 (3)): the M1-DX HDK (1.0.0, m0-final) beside the HDK under test (1.1.0, m2r1-none).
HDK_M1 = Path(ENV["DX_HDK"]).parent / "m55-apb3-reference-hdk-1.0.0"


def hdk_entry(root: Path) -> dict:
    manifest = (Path(root) / "hdk-manifest.json").read_bytes()
    return {"hdkId": "m55-apb3-reference-hdk", "version": json.loads(manifest)["version"], "manifestDigest": H(manifest)}


def write_policy(path: Path, keep=16, max_elf=4194304, hdks=None):
    bwrap = Path(ENV["DX_BWRAP"])
    value = {"schemaVersion": "xverse.dx-policy/1.0", "policyId": "dx.t011-host", "principalUid": os.geteuid(),
             "allowedHdks": [hdk_entry(root) for root in (hdks or [ENV["DX_HDK"]])],
             "firmware": {"maxElfBytes": max_elf, "maxAdmittedFirmware": 256, "maxStoreBytes": 1073741824},
             "run": {"enabled": True, "maxVirtualDurationNs": 1000000000, "maxWallTimeoutSeconds": 120},
             "debug": {"enabled": True, "maxLeaseSeconds": 3540, "maxAttachTimeoutSeconds": 120,
                       "allowMmioDebuggerReads": True},
             "sandbox": {"bwrapPath": str(bwrap), "bwrapSha256": H(bwrap.read_bytes())},
             "runtimeRoots": {"keep": keep}}
    path.write_text(json.dumps(value))
    return path


class Launcher:
    """`xverse-studio-dx` (dev lane, optional formal trio) or plain `xverse-studio` on a data root."""

    def __init__(self, label, data: Path, credential: Path, policy: Path | None, *, formal=False, dev=True,
                 plain=False, hdk=None):
        self.label, self.data, self.credential = label, data, credential
        self.port = free_port()
        self.origin = f"http://127.0.0.1:{self.port}"
        credential.mkdir(parents=True, mode=0o700, exist_ok=True)
        if plain:
            argv = [str(BIN / "xverse-studio"), "--data-dir", str(data), "--port", str(self.port),
                    "--static-dir", str(STUDIO / "apps/studio-web/dist")]
        else:
            argv = [str(BIN / "xverse-studio-dx"), "--data-dir", str(data), "--port", str(self.port),
                    "--static-dir", str(STUDIO / "apps/studio-web/dist")]
            if dev:
                hdk_root = str(hdk) if hdk else ENV["DX_HDK"]
                hdk_trust = str(hdk) + ".trust-candidate.json" if hdk else ENV["DX_HDK_TRUST"]
                argv += ["--dx-renode-root", ENV["RENODE_ROOT"], "--dx-hdk", hdk_root, "--dx-hdk-trust",
                         hdk_trust, "--dx-policy", str(policy)]
            argv += ["--local-client", "--local-client-dir", str(credential)]
        if formal:
            argv += ["--renode-root", ENV["RENODE_ROOT"], "--rtl-reference-bundle", ENV["RTL_BUNDLE"],
                     "--rtl-trust-record", ENV["RTL_TRUST_CANDIDATE"]]
        self.plain = plain
        self.log = open(OUT / f"launcher-{label}.log", "ab")
        self.process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1"})
        LAUNCHED.append(self)
        record({"step": f"launch {label}", "argv": argv})
        self.cookie = self.csrf = None
        self.wait_up()
        self.browser_cookie = None
        if not plain:  # a browser session of its own, from the one-use bootstrap token (Studio's login)
            cli_cookie, cli_csrf = self.cookie, self.csrf
            end = time.monotonic() + 30
            while time.monotonic() < end and not (self.data / "bootstrap.json").exists():
                time.sleep(0.2)
            if self.sign_in_bootstrap():
                self.browser_cookie = self.cookie
            self.cookie, self.csrf = cli_cookie, cli_csrf
        else:
            self.browser_cookie = self.cookie

    def wait_up(self, timeout=120):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.process.poll() is not None:
                raise RuntimeError(f"launcher {self.label} exited {self.process.returncode}")
            try:
                if self.plain:
                    bootstrap = self.data / "bootstrap.json"
                    if bootstrap.exists() and self.sign_in_bootstrap():
                        return
                else:
                    path = self.credential / "local-client.json"
                    if path.exists():
                        value = json.loads(path.read_bytes())
                        self.cookie, self.csrf = value["sessionCookie"], value["csrfToken"]
                        if self.request("GET", "/api/v1/session")[0] == 200:
                            return
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(0.2)
        raise RuntimeError(f"launcher {self.label} did not serve")

    def sign_in_bootstrap(self):
        token = json.loads((self.data / "bootstrap.json").read_bytes())["bootstrapToken"]
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/api/v1/session", body=json.dumps({"bootstrapToken": token}),
                               headers={"Host": f"127.0.0.1:{self.port}", "Origin": self.origin,
                                        "Content-Type": "application/json"})
            response = connection.getresponse()
            body = response.read()
            if response.status != 200:
                return False
            cookie = response.getheader("Set-Cookie", "").split(";")[0].split("=", 1)[1]
            self.cookie, self.csrf = cookie, json.loads(body)["csrfToken"]
            return True
        finally:
            connection.close()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            base = {"Host": f"127.0.0.1:{self.port}", "Origin": self.origin}
            if self.cookie:
                base["Cookie"] = "studio_session=" + self.cookie
            if self.csrf and method != "GET":
                base["X-CSRF-Token"] = self.csrf
            if body is not None:
                base["Content-Type"] = "application/json"
            connection.request(method, path, body=None if body is None else json.dumps(body),
                               headers={**base, **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            try:
                value = json.loads(data) if data else None
            except ValueError:
                value = None
            return response.status, value
        finally:
            connection.close()

    def stop(self, sig=signal.SIGINT, timeout=60):
        if self.process.poll() is None:
            self.process.send_signal(sig)
            try:
                self.process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        record({"step": f"stop {self.label}", "signal": int(sig), "exit": self.process.returncode})
        self.log.close()
        return self.process.returncode


def xdx(launcher, workspace, *args, timeout=600):
    argv = [str(XDX), *args, "--local-client-dir", str(launcher.credential), "--data-dir", str(launcher.data), "--json"]
    if workspace is not None:
        argv += ["--workspace", str(workspace)]
    environment = {**os.environ, "BROWSER": "true", "PYTHONDONTWRITEBYTECODE": "1"}
    environment.pop("DISPLAY", None)
    started = time.monotonic()
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=environment)
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    value = json.loads(lines[-1]) if lines else None
    record({"step": "xverse-dx " + " ".join(args), "argv": argv, "exit": completed.returncode,
            "seconds": round(time.monotonic() - started, 3), "result": value})
    return completed.returncode, value


def offline(*args, data: Path):
    argv = [str(BIN / "xverse-studio-dx"), "--data-dir", str(data), *args]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    record({"step": "offline " + " ".join(args[:2]), "argv": argv, "exit": completed.returncode,
            "stdout": completed.stdout[-4000:], "stderr": completed.stderr[-2000:]})
    return completed


def run_logged(argv, cwd, label, timeout=900):
    completed = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    record({"step": label, "argv": argv, "exit": completed.returncode, "stdout": completed.stdout[-2000:],
            "stderr": completed.stderr[-2000:]})
    return completed


def browser_state(launcher):
    """Studio's own bootstrap sign-in, taken right after the launch (the one-use token file does not stay), as a
    Playwright storage state."""
    cookie = launcher.browser_cookie
    path = WORK / f"state-{launcher.label}.json"
    path.write_text(json.dumps({"cookies": [{"name": "studio_session", "value": cookie, "domain": "127.0.0.1",
                                             "path": "/", "expires": -1, "httpOnly": True, "secure": False,
                                             "sameSite": "Strict"}], "origins": []}))
    path.chmod(0o600)
    return str(path)


def browser(grep, extra_env):
    """The Playwright procedure spec (headless Chromium from the local cache)."""
    env = {**os.environ, **extra_env, "DX_T009_OUT": str(OUT),
           "STUDIO_BROWSER_OUTPUT": str(WORK / ("browser-" + secrets.token_hex(3))),
           "STUDIO_BROWSER_REPORT": str(OUT / f"browser-{grep}.json")}
    argv = [str(STUDIO / "node_modules/.bin/playwright"), "test", "-c", str(HERE / "playwright.config.ts"), "--grep",
            grep]
    completed = subprocess.run(argv, cwd=STUDIO, capture_output=True, text=True, timeout=1800, env=env)
    (OUT / f"browser-{grep}.log").write_text(completed.stdout + completed.stderr)
    record({"step": f"playwright {grep}", "exit": completed.returncode})
    return completed.returncode


def ide_workspace(launcher, path: Path, elf: Path | None = None):
    path.mkdir(parents=True, exist_ok=True)
    if elf is not None:
        (path / "build").mkdir(exist_ok=True)
        shutil.copyfile(elf, path / "build" / "firmware-v1.elf")
    code, value = xdx(launcher, path, "ide-init", "--build-task", "build firmware-v1", "--elf",
                      "build/firmware-v1.elf", "--write")
    assert code == 0, value
    return json.loads((path / ".xverse-dx" / "config.json").read_bytes())


def build_sample(build: Path):
    sample = Path(ENV["DX_SAMPLE_WORKSPACE"])
    run_logged(["cmake", "-S", str(sample), "-B", str(build)], None, "cmake configure (reference ELF build)")
    run_logged(["cmake", "--build", str(build), "--target", "firmware-v1"], None, "cmake build firmware-v1")
    return build / "firmware-v1.elf"


# -- L-01 and L-16b -----------------------------------------------------------------------------------------

def l01_l16b():
    checks = Checks("l01-l16b")
    root = WORK / "r-f"
    data, credential = root / "data", root / "cred"
    policy = write_policy(root.parent / "policy-rf.json")
    first = Launcher("rf-dx-1", data, credential, policy, formal=True)
    status = first.request("GET", "/api/v1/dx/status")[1]
    checks.check("R_F fresh: no formal claims at launch", 0, status["formalPriorClaimsAtLaunch"])
    checks.check("R_F: dev lane available", True, status["available"])
    capabilities = first.request("GET", "/api/v1/capabilities")[1]
    formal = next(p for p in capabilities["providers"] if p["providerId"] == "renode.verilator")
    checks.check("R_F: formal provider enrolled", True, formal["available"])
    # L-01: both formal cases from the browser (sign-in, reference project, Apply, preflight, Start, results).
    code = browser("L-01", {"DX_T009_ORIGIN": first.origin, "DX_T009_STATE": browser_state(first)})
    report = json.loads((OUT / "l01-browser.json").read_text()) if (OUT / "l01-browser.json").exists() else {}
    checks.check("L-01 browser procedure exit", 0, code)
    oracle = {"poll-and-irq": {"firmwareVerdict": "pass", "caseAssessment": "pass", "cleanup": "released",
                               "words": [0x600D600D, 1, 0x23456789, 8]},
              "irq-disconnected": {"firmwareVerdict": "fail", "caseAssessment": "pass", "cleanup": "released",
                                   "words": [0xBAD00008, 0, 1, 6]}}
    for case, expected in oracle.items():
        observed = {key: (report.get(case) or {}).get(key) for key in expected}
        checks.check(f"L-01 {case} equals the 024 oracle", expected, observed)
    formal_runs = [report.get(case, {}).get("runId") for case in oracle]
    # One dev kind=run session on R_F (CLI).
    ws = WORK / "ws-rf"
    elf = build_sample(WORK / "fw")
    ide_workspace(first, ws, elf)
    code, value = xdx(first, ws, "run")
    dev_run = value["result"]["runId"] if code == 0 else None
    checks.check("R_F dev kind=run session", ["run-completed", GOOD], [value["result"]["stopReason"],
                                                                      value["result"]["observation"]["words"]]
                 if code == 0 else None)
    dev_root = value["result"]["runtimeRootName"] if code == 0 else None

    def formal_readiness(launcher):
        projects = launcher.request("GET", "/api/v1/projects")[1]["items"]
        project = next(p for p in projects if p["projectId"] == report["poll-and-irq"]["projectId"])
        preflight = launcher.request("POST", f"/api/v1/projects/{project['projectId']}/preflights",
                                     {"revision": project["revision"], "providerId": "renode.verilator"})[1]
        facts = {key: value for key, value in (preflight or {}).items()
                 if key in ("status", "dimensions", "diagnostics", "facts")}
        return json.loads(json.dumps(facts, sort_keys=True).replace(launcher.origin, "<origin>")), preflight

    first.stop(signal.SIGINT)
    # L-16b: rollback to plain xverse-studio with the same formal options on R_F.
    plain = Launcher("rf-plain", data, credential, None, formal=True, plain=True)
    checks.check("L-16b plain Studio usable (projects listed)", 200, plain.request("GET", "/api/v1/projects")[0])
    checks.check("L-16b DX routes absent (GET status)", 404, plain.request("GET", "/api/v1/dx/status")[0])
    checks.check("L-16b DX routes absent (POST projects)", True,
                 plain.request("POST", "/api/v1/dx/projects", {"name": "x", "irqConnected": True})[0] in (404, 405))
    plain_facts, plain_raw = formal_readiness(plain)
    (OUT / "l16b-readiness-plain.json").write_text(json.dumps(plain_raw, indent=2, sort_keys=True))
    plain.stop(signal.SIGINT)
    again = Launcher("rf-dx-2", data, credential, policy, formal=True)
    dx_facts, dx_raw = formal_readiness(again)
    (OUT / "l16b-readiness-dx.json").write_text(json.dumps(dx_raw, indent=2, sort_keys=True))
    checks.check("L-16b formal readiness identical under xverse-studio and xverse-studio-dx", plain_facts, dx_facts)
    # The 024 post-restart rule: the formal owner fences itself (internal reason PRIOR_CLAIMS_NOT_RETIRED); the
    # readiness projection shows ownership blocked with RTL_OWNER_RECOVERY_REQUIRED (reason OWNER_UNAVAILABLE).
    fence = [(dx_raw or {}).get("dimensions", {}).get("ownership"),
             sorted({d.get("code") for d in (dx_raw or {}).get("diagnostics", [])})]
    checks.check("L-16b formal readiness fenced (024 rule after formal runs)",
                 ["blocked", ["RTL_OWNER_RECOVERY_REQUIRED"]], fence)
    projection = again.request("GET", f"/api/v1/dx/runs/{dev_run}/session")[1] if dev_run else None
    checks.check("L-16b dev run of the first launch projects from its own root",
                 [dev_root, "valid", "run-completed"],
                 [projection["runtimeRootName"], projection["evidence"]["integrity"], projection["stopReason"]]
                 if projection else None)
    new_root = again.request("GET", "/api/v1/dx/status")[1]["runtimeRoot"]["name"]
    checks.check("L-16b relaunch uses a new runtime root", True, new_root != dev_root)
    again.stop(signal.SIGINT)
    return checks.save({"formalRuns": formal_runs, "devRun": dev_run})


# -- L-12 (with the L-07 workspace preparation, no IDE) ----------------------------------------------------------

def descendants_names(pid):
    names = set()
    children = subprocess.run(["ps", "-o", "pid=,comm=", "--ppid", str(pid)], capture_output=True, text=True).stdout
    for line in children.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            names.add(parts[1].strip())
            names |= descendants_names(int(parts[0]))
    return names


def l12():
    checks = Checks("l12")
    root = WORK / "dev"
    launcher = Launcher("dev-l12", root / "data", root / "cred", write_policy(WORK / "policy-l12.json"))
    hdk_source = Path(ENV["DX_SAMPLE_WORKSPACE"]).parent
    copy = WORK / "l07-copy"
    shutil.copytree(hdk_source / "sample-workspace", copy / "sample-workspace",
                    ignore=shutil.ignore_patterns("build"))
    shutil.copytree(hdk_source / "include", copy / "include")
    ws = copy / "sample-workspace"
    code, init = xdx(launcher, ws, "ide-init", "--build-task", "build firmware-v1", "--elf", "build/firmware-v1.elf",
                     "--write", "--merge-tasks")
    checks.check("L-07 preparation: ide-init --write --merge-tasks", [0, True], [code, init["result"]["tasksMerged"]]
                 if code == 0 else [code, None])
    run_logged(["cmake", "-S", ".", "-B", "build"], ws, "cmake configure (L-12)")
    results, forbidden = {}, set()
    for target in ("firmware-v1", "firmware-v2"):
        built = run_logged(["cmake", "--build", "build", "--target", target], ws, f"cmake --build {target}")
        checks.check(f"L-12 build {target}", 0, built.returncode)
        seen = set()
        process = subprocess.Popen([str(XDX), "run", "--elf", f"build/{target}.elf", "--local-client-dir",
                                    str(launcher.credential), "--data-dir", str(launcher.data), "--workspace", str(ws),
                                    "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   env={**os.environ, "BROWSER": "true"})
        while process.poll() is None:  # Studio-side process accounting during the run
            seen |= descendants_names(launcher.process.pid)
            time.sleep(0.2)
        out, err = process.communicate()
        value = json.loads([line for line in out.splitlines() if line.strip()][-1])
        record({"step": f"xverse-dx run --elf build/{target}.elf", "exit": process.returncode, "result": value})
        results[target] = value["result"]
        forbidden |= {name for name in seen if name in ("cmake", "make", "gmake", "ninja", "verilator", "cc1", "gcc",
                                                       "arm-none-eabi-gcc", "cc", "c++", "ld")}
        checks.check(f"L-12 {target} run", ["run-completed", "released", GOOD],
                     [value["result"]["stopReason"], value["result"]["cleanup"], value["result"]["observation"]["words"]])
    v1, v2 = results["firmware-v1"], results["firmware-v2"]
    checks.check("L-12 distinct firmware digests", True, v1["firmware"]["sha256"] != v2["firmware"]["sha256"])
    checks.check("L-12 same HDK manifest, model and installation digest", True, v1["hdk"] == v2["hdk"])
    checks.check("L-12 two runs", True, v1["runId"] != v2["runId"])
    checks.check("L-12 no build process under the launcher during the runs", [], sorted(forbidden))
    code = browser("L-12", {"DX_T009_ORIGIN": launcher.origin, "DX_T009_STATE": browser_state(launcher),
                            "DX_T009_PROJECT": init["result"]["projectId"],
                            "DX_T009_RUNS": json.dumps([v1["runId"], v2["runId"]])})
    checks.check("L-12 both runs visible in Studio (browser; screenshots)", 0, code)
    launcher.stop(signal.SIGINT)
    return checks.save({"runs": {"firmware-v1": v1["runId"], "firmware-v2": v2["runId"]}})


# -- L-17 --------------------------------------------------------------------------------------------------

def l17():
    checks = Checks("l17")
    root = WORK / "l17"
    data, credential = root / "data", root / "cred"
    policy = write_policy(WORK / "policy-l17.json", keep=1)
    elf = build_sample(WORK / "fw-l17")
    one = Launcher("l17-1", data, credential, policy)
    ws = WORK / "ws-l17"
    ide_workspace(one, ws, elf)
    code, a = xdx(one, ws, "run")
    status1 = one.request("GET", "/api/v1/dx/status")[1]
    checks.check("(1) run A exit 0, run-completed", [0, "run-completed"], [code, a["result"]["stopReason"]])
    checks.check("(1) devClaims.used 1 on the first root", 1, status1["devClaims"]["used"])
    root_a = status1["runtimeRoot"]["name"]
    one.stop(signal.SIGINT)
    two = Launcher("l17-2", data, credential, policy)
    status2 = two.request("GET", "/api/v1/dx/status")[1]
    checks.check("(2) new root, devClaims.used 0, owner available", [True, 0, "available"],
                 [status2["runtimeRoot"]["name"] != root_a, status2["devClaims"]["used"], status2["ownerState"]])
    code, b = xdx(two, ws, "run")
    checks.check("(2) run B exit 0", 0, code)
    code, sa = xdx(two, ws, "status", "--run-id", a["result"]["runId"])
    checks.check("(3) run A projects from its own root, integrity valid", [root_a, "valid"],
                 [sa["result"]["runtimeRootName"], sa["result"]["evidence"]["integrity"]] if code == 0 else None)
    root_b = status2["runtimeRoot"]["name"]
    two.stop(signal.SIGINT)
    write_policy(policy, keep=1, max_elf=4194304 * 2)  # (4) raise maxElfBytes
    three = Launcher("l17-3", data, credential, policy)
    code, c = xdx(three, ws, "run")
    root_c = three.request("GET", "/api/v1/dx/status")[1]["runtimeRoot"]["name"]
    checks.check("(4) run C exit 0 on a third root", [0, True], [code, root_c not in (root_a, root_b)])
    three.stop(signal.SIGINT)
    plan = offline("--dx-prune-runtime-roots", "plan", "--dx-policy", str(policy), data=data)
    plan_value = json.loads(plan.stdout)
    (OUT / "l17-prune-plan.json").write_text(json.dumps(plan_value, indent=2, sort_keys=True))
    classes = {item["name"]: item.get("class") or item.get("status") for item in plan_value.get("roots", [])}
    checks.check("(5) plan: third root kept-recent, the two older removable",
                 {root_c: "kept-recent", root_a: "removable", root_b: "removable"},
                 {name: classes.get(name) for name in (root_a, root_b, root_c)})
    applied = offline("--dx-prune-runtime-roots", "apply", "--dx-policy", str(policy), "--dx-prune-fingerprint",
                      plan_value["fingerprint"], data=data)
    (OUT / "l17-prune-apply.json").write_text(applied.stdout)
    pruned = json.loads((data / "dx" / "pruned-roots.json").read_text())
    checks.check("(5) apply exit 0; both older roots removed and listed", [0, sorted([root_a, root_b])],
                 [applied.returncode, sorted(entry["name"] for entry in pruned["entries"])])
    four = Launcher("l17-4", data, credential, policy)
    code, sa2 = xdx(four, ws, "status", "--run-id", a["result"]["runId"])
    record_a = four.request("GET", f"/api/v1/runs/{a['result']['runId']}")
    checks.check("(6) run A: DX_RUNTIME_ROOT_PRUNED, integrity unavailable, record intact",
                 [True, "unavailable", 200],
                 [("DX_RUNTIME_ROOT_PRUNED" in sa2["result"]["reasonCodes"]) if code == 0 else False,
                  sa2["result"]["evidence"]["integrity"] if code == 0 else None, record_a[0]])
    four.stop(signal.SIGINT)
    return checks.save({"roots": [root_a, root_b, root_c], "runs": [a["result"]["runId"], b["result"]["runId"],
                                                                   c["result"]["runId"]]})


# -- L-07 and L-11h (E-28: VS Code 1.147.0 + Cortex-Debug 1.12.1 and its four admitted mcu-debug dependencies) -------

VSCODE = Path("/usr/share/code/code")
DRIVER = HERE / "vscode-driver"
PROFILE_TEMPLATE = Path(os.environ["DX_VSCODE_PROFILE"])   # the profile the five VSIX were installed into (no network)
APERTURE = (0x40000000, 0x40000100)


def l07_copy(name):
    hdk_source = Path(ENV["DX_SAMPLE_WORKSPACE"]).parent
    copy = WORK / name
    shutil.copytree(hdk_source / "sample-workspace", copy / "sample-workspace", ignore=shutil.ignore_patterns("build"))
    shutil.copytree(hdk_source / "include", copy / "include")
    return copy / "sample-workspace"


def gdb_wrapper_dir():
    """A toolchain directory whose `arm-none-eabi-gdb` is the logging wrapper (all other tools: links to the real
    ones), so the generated launch.json names it and the raw MI and RSP logs are captured."""
    real = Path(shutil.which("arm-none-eabi-gdb")).resolve()
    directory = WORK / "armtc"
    if not directory.exists():
        directory.mkdir()
        for tool in real.parent.iterdir():
            if tool.name.startswith("arm-none-eabi-") and tool.name != "arm-none-eabi-gdb":
                (directory / tool.name).symlink_to(tool)
        shutil.copyfile(DRIVER / "gdb-wrapper.py", directory / "arm-none-eabi-gdb")
        (directory / "arm-none-eabi-gdb").chmod(0o755)
    return directory, real


def tree_pids(root):
    rows = subprocess.run(["ps", "-eo", "pid=,ppid="], capture_output=True, text=True).stdout.split()
    children = {}
    for pid, ppid in zip(rows[0::2], rows[1::2]):
        children.setdefault(int(ppid), []).append(int(pid))
    found, todo = set(), [root]
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.add(pid)
            todo += children.get(pid, [])
    return found


def remote_endpoints(pids):
    """TCP/UDP peers of the given processes that are not loopback (ss -tunap)."""
    lines = subprocess.run(["ss", "-tunapH"], capture_output=True, text=True).stdout.splitlines()
    peers = set()
    for line in lines:
        if not any(f"pid={pid}," in line for pid in pids):
            continue
        fields = line.split()
        peer = fields[5] if len(fields) > 5 else ""
        if peer and not peer.startswith(("127.", "[::1]", "[::ffff:127.", "*:", "0.0.0.0:", "[::]:")):
            peers.add(peer)
    return peers


def vscode(ws, mode, label, launcher, wrapper, real_gdb, controller=None):
    profile = WORK / f"vscode-{label}"
    shutil.copytree(PROFILE_TEMPLATE, profile, symlinks=True)
    out, control = OUT / f"{label}-driver.json", WORK / f"control-{label}"
    gdb_log = WORK / f"{label}-gdb.log"
    env = {**os.environ, "DX_L07_OUT": str(out), "DX_L07_MODE": mode, "DX_L07_CONTROL": str(control),
           "XVERSE_DX_LOCAL_CLIENT_DIR": str(launcher.credential), "DX_REAL_GDB": str(real_gdb),
           "DX_GDB_LOG": str(gdb_log), "DX_L07_EXTS": str(profile / "exts"), "PATH": str(wrapper) + os.pathsep + os.environ["PATH"]}
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    argv = [str(VSCODE), "--ozone-platform=headless", "--disable-gpu", "--no-sandbox",
            f"--user-data-dir={profile / 'ud'}", f"--extensions-dir={profile / 'exts'}",
            f"--extensionDevelopmentPath={DRIVER / 'ext'}", f"--extensionTestsPath={DRIVER / 'run.js'}",
            "--skip-welcome", "--skip-release-notes", "--disable-workspace-trust", str(ws)]
    record({"step": f"VS Code {label} ({mode})", "argv": argv})
    started = time.monotonic()
    log = open(OUT / f"{label}-vscode.log", "ab")
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env)
    peers, controlled = set(), None
    try:
        while process.poll() is None and time.monotonic() - started < 600:
            peers |= remote_endpoints(tree_pids(process.pid))
            if controller is not None and controlled is None and Path(str(control) + ".attached").exists():
                controlled = controller()
            time.sleep(0.5)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(30)
        log.close()
    record({"step": f"VS Code {label} exit", "exit": process.returncode, "seconds": round(time.monotonic() - started, 1),
            "nonLoopbackPeers": sorted(peers)})
    driver = json.loads(out.read_text()) if out.exists() else {}
    mi = gdb_log.read_text(errors="replace") if gdb_log.exists() else ""
    remote = Path(str(gdb_log) + ".remote")
    rsp = remote.read_text(errors="replace") if remote.exists() else ""
    (OUT / f"{label}-gdb-mi.log").write_text(mi)
    (OUT / f"{label}-gdb-remote.log").write_text(rsp)
    return process.returncode, driver, mi, rsp, peers, controlled


def interfaces():
    """Network interfaces visible to this procedure (E-28: L-07/L-11h run in a network namespace with loopback only,
    so nothing but loopback is reachable; VS Code's own background requests cannot leave the host)."""
    rows = Path("/proc/net/dev").read_text().splitlines()[2:]
    return sorted(row.split(":", 1)[0].strip() for row in rows)


def forbidden_mi(mi):
    lines = [line.strip() for line in mi.splitlines()]
    bad = []
    for line in lines:
        low = line.lower()
        command = low.split('"')[1] if low.startswith(("-interpreter-exec console", "interpreter-exec console")) and '"' in low else low.lstrip("0123456789-")
        if command.startswith(("load", "target-download")) or "monitor reset" in low or "monitor halt" in low:
            bad.append(line)
    return bad


def aperture_packets(rsp):
    """`m`/`x` memory-read packets GDB sent whose range intersects the IP register aperture."""
    import re
    hits = []
    for match in re.finditer(r"w \$([mx])([0-9a-fA-F]+),([0-9a-fA-F]+)", rsp):
        address, length = int(match.group(2), 16), int(match.group(3), 16)
        if length > 0 and address < APERTURE[1] and address + length > APERTURE[0]:
            hits.append(match.group(0))
    return hits


def runs_of(launcher, project):
    status, value = launcher.request("GET", f"/api/v1/runs?projectId={project}")
    items = value if isinstance(value, list) else (value or {}).get("items", [])
    return [item["runId"] for item in items] if status == 200 else None


def l07():
    checks = Checks("l07")
    root = WORK / "l07"
    ws = l07_copy("l07-copy")
    wrapper, real_gdb = gdb_wrapper_dir()
    path_env = str(wrapper) + os.pathsep + os.environ["PATH"]
    saved_path = os.environ["PATH"]
    os.environ["PATH"] = path_env
    try:
        # DX-T010 step 0 (3): the L-07 scratch copy is initialised under the M1-DX HDK (1.0.0), the launcher is
        # relaunched on the same data root with the HDK under test (1.1.0, policy allowing only it), and the copy is
        # rebound with `xverse-dx retarget --write`; the committed sample workspace is never touched.
        m1 = Launcher("dev-l07-m1", root / "data", root / "cred", write_policy(WORK / "policy-l07-m1.json",
                                                                               hdks=[HDK_M1]), hdk=HDK_M1)
        code, init = xdx(m1, ws, "ide-init", "--build-task", "build firmware-v1", "--elf",
                         "build/firmware-v1.elf", "--write", "--merge-tasks")
        before = json.loads((ws / ".xverse-dx" / "config.json").read_text()) if code == 0 else {}
        m1.stop()
        launcher = Launcher("dev-l07", root / "data", root / "cred", write_policy(WORK / "policy-l07.json"))
        code_r, retarget = xdx(launcher, ws, "retarget", "--write")
        after = json.loads((ws / ".xverse-dx" / "config.json").read_text())
    finally:
        os.environ["PATH"] = saved_path
    checks.check("preparation: ide-init --write --merge-tasks under HDK 1.0.0 (M1-DX)", [0, True, "1.0.0"],
                 [code, init["result"]["tasksMerged"] if code == 0 else None, before.get("hdkVersion")])
    rres = (retarget or {}).get("result") or {}
    checks.check("step 0 (3): retarget --write after the relaunch with HDK 1.1.0: exit 0, HDK retargeted, written, "
                 "config hdkVersion 1.1.0, same project and workspace key",
                 [0, True, True, "1.1.0", before.get("projectId"), before.get("workspaceKey")],
                 [code_r, rres.get("hdkRetargeted"), rres.get("written"), after.get("hdkVersion"),
                  after.get("projectId"), after.get("workspaceKey")])
    launch = json.loads((ws / ".vscode" / "launch.json").read_text())
    checks.check("launch.json names the toolchain directory on PATH (logging GDB wrapper)", str(wrapper),
                 launch["configurations"][0]["armToolchainPath"])
    project = init["result"]["projectId"]
    # (a) F5 normally.
    exit_a, a, mi, rsp, peers, _ = vscode(ws, "normal", "l07a", launcher, wrapper, real_gdb)
    tasks = {item["name"]: item["exitCode"] for item in a.get("tasks", [])}
    c = a.get("checks", {})
    checks.check("(a) VS Code driver exit 0; extensions installed", [0, ["marus25.cortex-debug@1.12.1",
                 "mcu-debug.debug-tracker-vscode@0.0.15", "mcu-debug.memory-view@0.0.24",
                 "mcu-debug.peripheral-viewer@1.4.6", "mcu-debug.rtos-views@0.0.7"]], [exit_a, a.get("extensions")])
    checks.check("(a) build task exit 0; xverse-dx debug exit 0", [0, 0],
                 [tasks.get("build firmware-v1"), tasks.get("xverse-dx: debug session")])
    checks.check("(a) F5 started a Cortex-Debug attach", True, c.get("started"))
    checks.check("(a) first stop: x/4wx 0x20000000 reads four zero words", ["0x00000000"] * 4, c.get("firstStopMailbox"))
    checks.check("(a) break main: stopped in main", "main", (c.get("mainFrame") or {}).get("function"))
    checks.check("(a) Step Over one line: still main, another line", True,
                 bool(c.get("stepFrame")) and c["stepFrame"]["function"] == "main"
                 and c["stepFrame"]["line"] != (c.get("mainFrame") or {}).get("line"))
    checks.check("(a) IP_IRQHandler hit once", 1, c.get("irqHits"))
    checks.check("(a) stop debugging; postDebugTask xverse-dx stop exit 0", [True, 0],
                 [c.get("terminated"), tasks.get("xverse-dx: stop session")])
    checks.check("(a) raw MI log: no load, monitor reset, monitor halt", [], forbidden_mi(mi))
    argv_lines = [line for line in mi.splitlines() if line.startswith("ARGV ")]
    checks.check("(a) GDB started with remotetimeout 30 before the connect (debuggerArgs -iex; E-32)", True,
                 bool(argv_lines) and "-iex set remotetimeout 30" in argv_lines[0])
    checks.check("(a) raw RSP log present and no m/x packet to the aperture", [True, []],
                 [bool(rsp.strip()), aperture_packets(rsp)])
    runs = runs_of(launcher, project) or []
    session_run = runs[0] if runs else None
    code, status = xdx(launcher, ws, "status", "--run-id", session_run) if session_run else (None, None)
    result = (status or {}).get("result") or {}
    checks.check("(a) one developer session; refusedMmioReads == 0; cleanup released",
                 [1, 0, "released"], [len(runs), (result.get("debug") or {}).get("refusedMmioReads"), result.get("cleanup")])
    checks.check("(a) network: loopback only (network namespace) and no non-loopback connection by VS Code",
                 [["lo"], []], [interfaces(), sorted(peers)])
    # (b) a failing build: no session, no attach.
    main_c = ws / "src" / "main.c"
    original = main_c.read_bytes()
    main_c.write_bytes(original + b"\n#error DX-T009 L-07 (b): deliberately failing build\n")
    try:
        exit_b, b, mi_b, _rsp_b, peers_b, _ = vscode(ws, "failing", "l07b", launcher, wrapper, real_gdb)
    finally:
        main_c.write_bytes(original)
    tasks_b = {item["name"]: item["exitCode"] for item in b.get("tasks", [])}
    checks.check("(b) build task failed; xverse-dx debug never started", [True, False],
                 [tasks_b.get("build firmware-v1") not in (0, None), "xverse-dx: debug session" in b.get("taskStarts", [])])
    checks.check("(b) no debug session, no attach (no GDB started)", [False, None, ""],
                 [b.get("checks", {}).get("started"), b.get("checks", {}).get("activeSession"), mi_b])
    checks.check("(b) no new run in Studio", runs, runs_of(launcher, project))
    checks.check("(b) network: loopback only (network namespace) and no non-loopback connection by VS Code",
                 [["lo"], []], [interfaces(), sorted(peers_b)])
    launcher.stop(signal.SIGINT)
    return checks.save({"runs": runs, "project": project})


def renode_pids(launcher):
    found = []
    for pid in tree_pids(launcher.process.pid):
        try:
            if Path(f"/proc/{pid}/comm").read_text().strip().startswith(("renode", "Renode", "mono")):
                found.append(pid)
        except OSError:
            pass
    return found


def gone(pids, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not any(Path(f"/proc/{pid}").exists() and "Z" not in (Path(f"/proc/{pid}/stat").read_text().split()[2:3] or ["Z"])
                   for pid in pids if Path(f"/proc/{pid}/stat").exists()):
            return True
        time.sleep(0.05)
    return False


def l11h():
    """NS-17 repeated with VS Code attached: SIGKILL the launcher during the attached session, renode gone <= 2 s,
    relaunch: the run is unknown (stranded, counted), a new root, and a new debug session in the same workspace."""
    checks = Checks("l11h")
    root = WORK / "l11h"
    data, credential = root / "data", root / "cred"
    policy = write_policy(WORK / "policy-l11h.json")
    first = Launcher("dev-l11h-1", data, credential, policy)
    ws = l07_copy("l11h-copy")
    wrapper, real_gdb = gdb_wrapper_dir()
    saved_path = os.environ["PATH"]
    os.environ["PATH"] = str(wrapper) + os.pathsep + saved_path
    try:
        code, init = xdx(first, ws, "ide-init", "--build-task", "build firmware-v1", "--elf", "build/firmware-v1.elf",
                         "--write", "--merge-tasks")
    finally:
        os.environ["PATH"] = saved_path
    checks.check("preparation: ide-init", 0, code)
    project = init["result"]["projectId"]
    root_one = first.request("GET", "/api/v1/dx/status")[1]["runtimeRoot"]["name"]
    observed = {}

    def controller():
        runs = runs_of(first, project) or []
        observed["run"] = runs[0] if runs else None
        observed["renode"] = renode_pids(first)
        observed["keyDirectory"] = json.loads((ws / ".xverse-dx" / "config.json").read_text())["socketPath"]
        killed = time.monotonic()
        first.process.send_signal(signal.SIGKILL)
        first.process.wait(10)
        observed["renodeGoneWithin2s"] = gone(observed["renode"], 2.0)
        observed["renodeGoneSeconds"] = round(time.monotonic() - killed, 3)
        observed["staleKeyDirectoryLeft"] = Path(observed["keyDirectory"]).parent.exists()
        # review X9R2-06: no process IDs in the record (the renode count only)
        record({"step": "SIGKILL dev-l11h-1 during the attached VS Code session",
                **{key: value for key, value in observed.items() if key != "renode"},
                "renodeProcesses": len(observed["renode"])})
        Path(str(WORK / "control-l11h") + ".killed").write_text("1")
        return True

    exit_code, driver, _mi, _rsp, peers, controlled = vscode(ws, "hold", "l11h", first, wrapper, real_gdb, controller)
    c = driver.get("checks", {})
    checks.check("VS Code attached (first stop, mailbox zero) before the kill", [True, ["0x00000000"] * 4, True],
                 [c.get("started"), c.get("firstStopMailbox"), controlled])
    checks.check("renode gone <= 2 s after the launcher SIGKILL", True, observed.get("renodeGoneWithin2s"))
    checks.check("VS Code saw the debug session end on the next debugger action (Continue)", [True, None],
                 [c.get("terminatedAfterMs") is not None, c.get("stopDebuggingNeeded")])
    checks.check("network: loopback only (network namespace) and no non-loopback connection by VS Code",
                 [["lo"], []], [interfaces(), sorted(peers)])
    second = Launcher("dev-l11h-2", data, credential, policy)
    checks.check("the killed session left its key directory; the relaunch removed it (E-28 (3))", [True, False],
                 [observed.get("staleKeyDirectoryLeft"), Path(observed["keyDirectory"]).parent.exists()])
    status = second.request("GET", "/api/v1/dx/status")[1]
    run = second.request("GET", f"/api/v1/runs/{observed.get('run')}")[1] or {}
    cleanup = run.get("cleanup")
    cleanup = cleanup.get("status") if isinstance(cleanup, dict) else cleanup
    checks.check("relaunch: the killed session's run is unknown (stranded, counted)", ["unknown", "unknown", 1],
                 [run.get("state"), cleanup, status["strandedRuns"]])
    checks.check("relaunch: a new runtime root", True, status["runtimeRoot"]["name"] != root_one)
    code, debug = xdx(second, ws, "debug")
    attach = ((debug or {}).get("result") or {}).get("debug", {}).get("attach") or {}
    checks.check("a new debug session in the same workspace starts (key directory reclaimed)",
                 [0, observed.get("keyDirectory")], [code, attach.get("socketPath")])
    code_stop, _stop = xdx(second, ws, "stop")
    checks.check("xverse-dx stop of the new session exit 0", 0, code_stop)
    second.stop(signal.SIGINT)
    return checks.save({"run": observed.get("run"), "observed": {key: value for key, value in observed.items()
                                                                  if key != "renode"}})


PROCEDURES = {"l01-l16b": l01_l16b, "l07": l07, "l11h": l11h, "l12": l12, "l17": l17}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True)
    summary = {}
    try:
        for name in sys.argv[2:]:
            try:
                summary[name] = PROCEDURES[name]()["pass"]
            except Exception as error:  # a procedure error is a FAIL with its reason, never a pass
                summary[name] = False
                record({"procedure": name, "error": f"{type(error).__name__}: {error}"})
                for launched in LAUNCHED:
                    if launched.process.poll() is None:
                        launched.process.send_signal(signal.SIGINT)
    finally:
        for launched in LAUNCHED:
            if launched.process.poll() is None:
                launched.process.kill()
        subprocess.run(["chmod", "-R", "u+w", str(WORK)], capture_output=True)
        shutil.rmtree(WORK, ignore_errors=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, sort_keys=True))

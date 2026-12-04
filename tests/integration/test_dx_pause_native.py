"""DX-T006 PA-01..PA-09: pause and MMIO qualification measurements (contracts/debug-session.md section 8).

Live GDB/MI stimuli (`--interpreter=mi2 -nx`, generated memory regions applied first) over the published
socket of real debug sessions, compared with unhalted `kind=run` baselines of the same ELF. `P` (the probe's
STATUS poll count) is read from the session's `at-stop`/`after-run` observation (`mailboxResult`).

Recorded deviation DX-T006-D2: `dx_probe_irq_armed` exists only in `firmware-probe-live-irq` (tasks.md
DX-T003 probe list), so PA-02/PA-03 and PA-08 run that build; its first phase is the probe's (same `P`,
checked here against its own unhalted baseline). Instruction addresses are located by disassembling the
ELF (`arm-none-eabi-objdump`): the `START` store is the `str` of `ip_write`, a `STATUS` load the `ldr` of
`ip_read`. Each case prints one `PA-RESULT` JSON line; PA-05..PA-08 record a classification (qualified or
unsupported, with the observed values) and fail only when the measurement itself cannot be made.
"""

from __future__ import annotations

import json
import re
import subprocess
import time

import pytest

import dx_native as N
from dx_native import dx_isolated_runtime, dx_no_leftover_key_dirs  # noqa: F401  (E-35 (5): isolated XDG_RUNTIME_DIR)

GOOD_VERDICT = 0x600D600D


@pytest.fixture(scope="module")
def fw():
    paths = N.firmware()
    return {name: path.read_bytes() for name, path in paths.items()} | {"paths": paths}


@pytest.fixture(scope="module")
def launcher(tmp_path_factory):
    N.LAUNCHED.clear()
    launched = N.Launcher(tmp_path_factory.mktemp("pa") / "l1").wait_up()
    yield launched
    launched.stop()
    assert N.reap_survivors() == 0


@pytest.fixture(scope="module")
def baselines(launcher, fw):
    values = {}
    for name in ("firmware-probe", "firmware-probe-live-irq"):
        words = []
        for _index in range(2):
            run_id, _p = launcher.session(fw[name], N.RUN)
            final = launcher.wait_terminal(run_id, timeout=90)
            assert final["stopReason"] == "run-completed", final
            words.append(final["observation"]["words"])
        values[name] = words
    return values


def report(case, **values):
    print("PA-RESULT " + json.dumps({"case": case, **values}, sort_keys=True))


def disassembly(elf):
    text = subprocess.run(["arm-none-eabi-objdump", "-d", str(elf)], capture_output=True, text=True,
                          check=True, timeout=60).stdout
    functions, current = {}, None
    for line in text.splitlines():
        header = re.match(r"^([0-9a-f]+) <([^>]+)>:$", line)
        if header:
            current = header.group(2)
            functions[current] = []
            continue
        instruction = re.match(r"^\s+([0-9a-f]+):\s+(?:[0-9a-f]{4}\s?)+\s+(\S+)\s*(.*)$", line)
        if instruction and current:
            functions[current].append((int(instruction.group(1), 16), instruction.group(2), instruction.group(3)))
    return functions


def locate(elf):
    functions = disassembly(elf)
    [store] = [address for address, op, args in functions["ip_write"] if op == "str" and args.startswith("r3, [r2")]
    [load] = [(address, args.split(",")[0]) for address, op, args in functions["ip_read"]
              if op == "ldr" and "[r3" in args and "#0]" in args]
    return {"startStore": store, "statusLoad": load[0], "loadRegister": load[1]}


ACTIVE = []


@pytest.fixture(autouse=True)
def no_session_left_behind(launcher):
    """Review X9-01: a failed case stops its own session (its GDB closed first), so the next case does not find the
    developer owner busy (the cascade of DX-T009 run 1); a stop that fails is reported."""
    ACTIVE.clear()
    yield
    for debug in list(ACTIVE):
        if debug.gdb is not None and debug.gdb.process.poll() is None:  # finish() already closed it otherwise
            debug.gdb.close()
        if launcher.projection(debug.run_id)["state"] not in ("stopped", "failed"):
            try:
                launcher.command(debug.run_id, "stop")
            except AssertionError:
                pass  # it ended by itself meanwhile
        launcher.wait_terminal(debug.run_id)
    ACTIVE.clear()


class Debug:
    """A ready debug session plus a live GDB/MI client attached through the published socket."""

    def __init__(self, launcher, fw, elf, *, mmio="refuse"):
        self.launcher = launcher
        self.run_id, _p = launcher.session(fw[elf], N.debug_session(N.workspace_key(), mmio=mmio))
        self.gdb = None
        ACTIVE.append(self)
        value = launcher.wait_ready(self.run_id)
        # Review X9-01: wait_ready also returns for a session that failed or stopped; a measurement then never
        # connects to it (the failure is reported with the session's own outcome, not as a GDB connect error).
        assert value["readiness"]["status"] == "ready" and value["state"] not in ("stopped", "failed"), value
        self.gdb = N.GdbMi(fw["paths"][elf])
        for command in N.REGIONS:
            self.cli(command)
        result, lines = self.gdb.command(f"-target-select extended-remote {value['debug']['attach']['socketPath']}")
        assert result and "^connected" in result, lines

    def cli(self, command):
        result, lines = self.gdb.command('-interpreter-exec console "' + command.replace('"', '\\"') + '"')
        return result, lines

    def mi(self, command, timeout=60):
        return self.gdb.command(command, timeout)

    def run_to(self, location, condition=None):
        self.mi(f'-break-insert -c "{condition}" {location}' if condition else f"-break-insert {location}")
        result, _lines = self.mi("-exec-continue")
        assert result and "^running" in result, result
        stopped, lines = self.gdb.wait_stopped(60)
        assert stopped and "breakpoint-hit" in stopped, lines
        return stopped

    def pc(self):
        result, _lines = self.mi("-data-evaluate-expression $pc")
        return int(re.search(r'value="(0x[0-9a-f]+)', result).group(1), 16)

    def register(self, name):
        result, _lines = self.mi(f"-data-evaluate-expression ${name}")
        return int(re.search(r'value="(-?\d+|0x[0-9a-f]+)', result).group(1), 0) & 0xFFFFFFFF

    def stepi(self):
        result, _lines = self.mi("-exec-step-instruction")
        assert result and "^running" in result, result
        stopped, lines = self.gdb.wait_stopped(30)
        assert stopped, lines
        return stopped

    def finish(self):
        """Delete breakpoints, continue to the end, stop the session; returns the at-stop words."""
        self.mi("-break-delete")
        self.mi("-exec-continue")
        time.sleep(2.0)
        self.launcher.command(self.run_id, "stop")
        final = self.launcher.wait_terminal(self.run_id)
        self.gdb.close()
        assert final["observation"]["status"] == "observed", final
        return final["observation"]["words"], final


def good(words, p_base):
    return (words["verdictWord"], words["irqCount"], words["stage"], words["mailboxResult"]) == \
        (GOOD_VERDICT, 1, 8, p_base)


def test_pa01_unhalted_baselines_are_equal(baselines):
    for name, (first, second) in baselines.items():
        report("PA-01", elf=name, pBase1=first["mailboxResult"], pBase2=second["mailboxResult"])
        assert first == second and first["verdictWord"] == GOOD_VERDICT and first["stage"] == 8
    assert baselines["firmware-probe"][0]["mailboxResult"] == baselines["firmware-probe-live-irq"][0]["mailboxResult"]


def test_pa02_pa03_breakpoint_halt_and_halt_across_the_irq(launcher, fw, baselines):
    p_base = baselines["firmware-probe-live-irq"][0]["mailboxResult"]
    debug = Debug(launcher, fw, "firmware-probe-live-irq")
    debug.cli("monitor start")
    debug.run_to("dx_probe_after_start")
    time.sleep(2)
    debug.mi("-break-delete")
    debug.run_to("dx_probe_irq_armed")
    time.sleep(2)
    words, _final = debug.finish()
    report("PA-02", pHalt=words["mailboxResult"], pBase1=p_base)
    report("PA-03", words=words)
    assert words["mailboxResult"] == p_base
    assert (words["irqCount"], words["stage"], words["verdictWord"]) == (1, 8, GOOD_VERDICT)


def test_pa04_opted_in_debugger_reads_advance_the_rtl(launcher, fw, baselines):
    p_base = baselines["firmware-probe"][0]["mailboxResult"]
    debug = Debug(launcher, fw, "firmware-probe", mmio="allow")
    debug.cli("monitor start")
    debug.run_to("dx_probe_after_start")
    debug.cli("mem 0x40000000 0x40000100 rw")
    for _read in range(3):
        result, lines = debug.cli("x/1wx 0x40000010")
        assert result and "^done" in result, lines
    words, final = debug.finish()
    report("PA-04", pRead=words["mailboxResult"], pBase1=p_base)
    assert words["mailboxResult"] < p_base and final["debug"]["refusedMmioReads"] == 0


def test_pa05_clocking_model(launcher, fw, baselines):
    p_base = baselines["firmware-probe"][0]["mailboxResult"]
    run_id, _p = launcher.session(fw["firmware-probe-delay"], N.RUN)
    final = launcher.wait_terminal(run_id, timeout=90)
    p_delay = final["observation"]["words"]["mailboxResult"]
    classification = "time-driven" if p_delay < p_base else "transaction-driven" if p_delay == p_base else "other"
    report("PA-05", pDelay=p_delay, pBase1=p_base, classification=classification)
    assert final["observation"]["words"]["verdictWord"] == GOOD_VERDICT and classification != "other"


def test_pa06_instruction_step_across_mmio(launcher, fw, baselines):
    p_base = baselines["firmware-probe"][0]["mailboxResult"]
    where = locate(fw["paths"]["firmware-probe"])
    debug = Debug(launcher, fw, "firmware-probe")
    debug.cli("monitor start")
    debug.run_to("dx_probe_before_start")
    passed_store = passed_load = False
    steps = 0
    while steps < 64 and not (passed_store and passed_load):
        pc = debug.pc()
        debug.stepi()
        steps += 1
        passed_store |= pc == where["startStore"]
        passed_load |= passed_store and pc == where["statusLoad"]
        time.sleep(1)
    words, _final = debug.finish()
    qualified = passed_store and passed_load and good(words, p_base)
    report("PA-06", steps=steps, passedStore=passed_store, passedLoad=passed_load, pStep=words["mailboxResult"],
           pBase1=p_base, words=words, mode="instructionStep", classification="qualified" if qualified
           else "unsupported")
    assert passed_store and passed_load, "the stepping did not cross both MMIO instructions within 64 steps"


def test_pa07_halt_with_a_pending_irq(launcher, fw, baselines):
    p_base = baselines["firmware-probe"][0]["mailboxResult"]
    debug = Debug(launcher, fw, "firmware-probe")
    debug.cli("monitor start")
    debug.run_to("dx_probe_irq_pending")
    time.sleep(2)
    debug.cli("mem 0xe000e200 0xe000e204 ro")
    result, _lines = debug.mi("-data-read-memory-bytes 0xe000e200 4")
    ispr0 = int.from_bytes(bytes.fromhex(re.search(r'contents="([0-9a-f]+)"', result).group(1)), "little")
    hits = 0
    debug.mi("-break-insert IP_IRQHandler")
    debug.mi("-exec-continue")
    stopped, _lines = debug.gdb.wait_stopped(30)
    while stopped and "IP_IRQHandler" in stopped:
        hits += 1
        debug.mi("-exec-continue")
        stopped, _lines = debug.gdb.wait_stopped(3)
    if stopped is None:
        debug.mi("-exec-interrupt")
        debug.gdb.wait_stopped(10)
    words, _final = debug.finish()
    qualified = bool(ispr0 & 1) and hits == 1 and good(words, p_base)
    report("PA-07", ispr0=ispr0, handlerHits=hits, pPend=words["mailboxResult"], pBase1=p_base, words=words,
           mode="pendingIrqHalt", classification="qualified" if qualified else "unsupported")
    assert result and "^done" in result


def test_pa08_step_with_an_enabled_pending_irq(launcher, fw, baselines):
    p_base = baselines["firmware-probe-live-irq"][0]["mailboxResult"]
    functions = disassembly(fw["paths"]["firmware-probe-live-irq"])
    handler = {address for address, _op, _args in functions["IP_IRQHandler"]}
    main = {address for address, _op, _args in functions["main"]}
    debug = Debug(launcher, fw, "firmware-probe-live-irq")
    debug.cli("monitor start")
    debug.run_to("dx_probe_irq_armed")
    debug.mi("-break-insert IP_IRQHandler")
    entered, steps = 0, 0
    inside = False
    while steps < 400:
        debug.stepi()
        steps += 1
        pc = debug.pc()
        now_inside = pc in handler
        if now_inside and not inside:
            entered += 1
        inside = now_inside
        if entered:
            break
        time.sleep(0.2)
    for _next in range(200):
        if debug.pc() in main:
            break
        debug.mi("-exec-next")
        debug.gdb.wait_stopped(30)
    words, _final = debug.finish()
    qualified = entered == 1 and good(words, p_base)
    report("PA-08", steps=steps, handlerEntries=entered, pIrqStep=words["mailboxResult"], pBase1=p_base,
           words=words, mode="stepWithPendingIrq", classification="qualified" if qualified else "unsupported")
    assert steps <= 400


def test_pa09_no_partial_apb_transfer_is_observable(launcher, fw, baselines):
    p_base = baselines["firmware-probe"][0]["mailboxResult"]
    where = locate(fw["paths"]["firmware-probe"])
    debug = Debug(launcher, fw, "firmware-probe")
    debug.cli("monitor start")
    debug.run_to("dx_probe_before_id_read")
    debug.run_to(f"*{where['statusLoad']:#x}")  # the ldr of REG_ID inside ip_read
    debug.stepi()
    loaded = debug.register(where["loadRegister"])
    time.sleep(2)
    debug.mi("-break-delete")
    debug.run_to(f"*{where['startStore']:#x}", "$r2 == 0x4000000c")  # the START store to REG_CONTROL
    debug.stepi()
    time.sleep(2)
    words, _final = debug.finish()
    report("PA-09", loaded=f"{loaded:#010x}", words=words, pBase1=p_base)
    assert loaded == 0x58565254
    assert good(words, p_base)

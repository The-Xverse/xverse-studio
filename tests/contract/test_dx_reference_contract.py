"""DX-T004 RC-01: every reference_contract constant is derived from the pinned HDK platform descriptions
and the sample workspace linker script (design.md 7.4)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re

import pytest

from xverse_studio_dx import reference_contract as rc


def env_path(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"test environment variable {name} is not set (source the DX test environment file)")
    return Path(value)


def H(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _memory(text, name):
    match = re.search(rf"^{name}: Memory\.MappedMemory @ sysbus (0x[0-9a-fA-F]+)\n\s+size: (0x[0-9a-fA-F]+)$",
                      text, re.M)
    assert match, name
    base = int(match.group(1), 16)
    return base, base + int(match.group(2), 16)


def test_rc01_constants_are_derived_from_the_pinned_descriptions_and_linker_script():
    hdk = env_path("DX_HDK")
    texts = {name: (hdk / "platform" / name).read_bytes() for name in rc.PLATFORM_DIGESTS}
    # The two reviewed digests.
    assert {name: H(data) for name, data in texts.items()} == rc.PLATFORM_DIGESTS
    for name, data in texts.items():
        text = data.decode()
        assert _memory(text, "rom") == rc.ROM
        assert _memory(text, "ram") == rc.RAM
        nvic = re.search(r"^nvic: IRQControllers\.NVIC @ sysbus (0x[0-9a-fA-F]+)$", text, re.M)
        assert int(nvic.group(1), 16) == rc.NVIC_BASE
        ip = re.search(r"^ip: CoSimulated\.CoSimulatedPeripheral @ sysbus <(0x[0-9a-fA-F]+), \+(0x[0-9a-fA-F]+)>$",
                       text, re.M)
        assert (int(ip.group(1), 16), int(ip.group(1), 16) + int(ip.group(2), 16)) == rc.APERTURE
        assert int(re.search(r"^\s+frequency: (\d+)$", text, re.M).group(1)) == rc.IP_FREQUENCY_HZ
        wiring = re.findall(r"^\s+(\d+) -> nvic@(\d+)$", text, re.M)
        if name == "platform.repl":
            assert wiring == [("0", str(rc.IP_IRQ_LINE))]
        else:
            assert wiring == []  # deliberately disconnected for the negative case
    # Mailbox and user RAM from the reference linker script: RAM origin is the first byte after the mailbox.
    link = (env_path("DX_SAMPLE_WORKSPACE") / "link.ld").read_text()
    rom = re.search(r"ROM \(rx\)\s*: ORIGIN = (0x[0-9a-fA-F]+), LENGTH = (\d+)K", link)
    assert (int(rom.group(1), 16), int(rom.group(1), 16) + int(rom.group(2)) * 1024) == rc.ROM
    ram = re.search(r"RAM \(rwx\)\s*: ORIGIN = (0x[0-9a-fA-F]+), LENGTH = (\d+)K - (\d+)", link)
    origin = int(ram.group(1), 16)
    end = origin + int(ram.group(2)) * 1024 - int(ram.group(3))
    assert (rc.RAM[0], origin) == rc.MAILBOX
    assert (origin, end) == rc.RAM_USER
    assert end == rc.RAM[1] and rc.MAILBOX[1] - rc.MAILBOX[0] == 16
    assert rc.LOAD_REGIONS == (rc.ROM, rc.RAM_USER)
    assert rc.CONTRACT_REF == "urn:xverse:verification:m55-apb3-reference:v1"

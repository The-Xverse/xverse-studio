"""Reviewed reference memory map, IP aperture and platform-description digests (design.md 7.4).

One reviewed unit: the half-open address ranges below are derived from the two pinned Renode platform
descriptions (`platform.repl`, `platform-no-irq.repl`) and the reference linker script; RC-01 re-derives
every constant from those bytes. Changing any constant or digest requires a reviewed 025 amendment.
"""

from __future__ import annotations

CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1"

PLATFORM_DIGESTS = {
    "platform.repl": "sha256:0b8057bddd1778191e0760dd9bce8eef2f6673f9a760ff4bcc2d60e3f0bfbd10",
    "platform-no-irq.repl": "sha256:cd07d01804212c6998a43751d9f6a0fa966198967da42e3968c67966ab73981e",
}

# Half-open [start, end) ranges.
ROM = (0x00000000, 0x00010000)
RAM = (0x20000000, 0x20010000)
MAILBOX = (0x20000000, 0x20000010)
RAM_USER = (0x20000010, 0x20010000)
APERTURE = (0x40000000, 0x40000100)
NVIC_BASE = 0xE000E000
IP_IRQ_LINE = 0
IP_FREQUENCY_HZ = 1000000

# Load rules of elf-admission.md section 3 use only ROM and RAM_USER.
LOAD_REGIONS = (ROM, RAM_USER)


def platform_file(irq_connected: bool) -> str:
    """HDK platform description selected by the session's IRQ wiring."""
    return "platform.repl" if irq_connected else "platform-no-irq.repl"

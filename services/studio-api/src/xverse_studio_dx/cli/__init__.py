"""`xverse-dx`: thin command-line client over Studio's DX routes (platform 025 contracts/cli.md).

Modules: `main` (argument parsing, commands, output), `client` (credential, HTTP, code table), `workspace`
(`.xverse-dx/` files, lock, pending/handle lifecycle, ELF staging). Every module imports only the standard
library and `xverse_studio_dx.cli.*` (`test_cli_imports_stdlib_only`).
"""

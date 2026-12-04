#!/bin/bash
# Quiet-host check: exit 0 when the host is free for a DX run; prints the reason otherwise.
VSDX_ROOT=${VSDX_ROOT:?source env.sh first}
busy=0
if [ -e "$VSDX_ROOT/HOST-RESERVED" ]; then echo "HOST-RESERVED present"; busy=1; fi
if ps -eo args | grep -E 'studio-002|platform-024' | grep -v grep >/dev/null; then echo "a studio-002/platform-024 process is running"; busy=1; fi
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) uptime:$(uptime | sed 's/.*load average/ load average/') busy=$busy"
exit $busy

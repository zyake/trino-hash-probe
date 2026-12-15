"""Persistent Trino client. Each request is one line of SQL from three_way.py."""
import json
import sys
from client import query

for line in sys.stdin:
    rows, stats = query(line.strip())
    payload = dict(rows=rows, server_ms=stats['elapsedTimeMillis'],
                   reported_cpu_ms=stats['cpuTimeMillis'], input_rows=stats['processedRows'],
                   physical_bytes=stats['physicalInputBytes'], exchange_bytes=stats['internalNetworkInputBytes'],
                   spilled=stats.get('spilledBytes', 0))
    print(json.dumps(payload, separators=(',', ':')),flush=True)

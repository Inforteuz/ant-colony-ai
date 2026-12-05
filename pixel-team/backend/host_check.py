"""Read-only resource sampling for the Linux host running Studio."""

import asyncio
import os
import time
from pathlib import Path

GIB = 1024**3
SAMPLE_SECONDS = 1


def cpu_totals():
    values = [
        int(value)
        for value in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    ]
    return sum(values), values[3]


async def sample_host():
    started, idle_before = cpu_totals()
    await asyncio.sleep(SAMPLE_SECONDS)
    ended, idle_after = cpu_totals()
    memory = {
        row.split(":", 1)[0]: int(row.split()[1]) * 1024
        for row in Path("/proc/meminfo").read_text().splitlines()
        if row.startswith(("MemTotal:", "MemAvailable:"))
    }
    disk = os.statvfs("/")
    idle_pct = round(100 * (idle_after - idle_before) / (ended - started), 1)
    return {
        "recorded_at": time.time(),
        "ram_available_gib": round(memory["MemAvailable"] / GIB, 2),
        "ram_total_gib": round(memory["MemTotal"] / GIB, 2),
        "disk_available_gib": round(disk.f_bavail * disk.f_frsize / GIB, 2),
        "disk_total_gib": round(disk.f_blocks * disk.f_frsize / GIB, 2),
        "cpu_idle_pct": idle_pct,
        "cpu_sample_seconds": SAMPLE_SECONDS,
        "vcpus": os.cpu_count() or 1,
    }

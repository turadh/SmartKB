"""Host numbers for the monitor page. Missing collectors stay 未采集."""

from __future__ import annotations

import shutil
from pathlib import Path


def host_snapshot(path: Path) -> dict:
    disk = shutil.disk_usage(path if path.exists() else Path.cwd())
    disk_percent = round(disk.used / disk.total * 100, 1) if disk.total else None
    try:
        import psutil
    except ImportError:
        return {"cpu": "未采集", "memory": "未采集", "disk_percent": disk_percent}
    return {
        "cpu": psutil.cpu_percent(interval=0.1),
        "memory": psutil.virtual_memory().percent,
        "disk_percent": disk_percent,
    }

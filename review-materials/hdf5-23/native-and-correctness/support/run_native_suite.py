"""Small interleaved warm-cache benchmark; each read uses a fresh process."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument("--executable", default="./native_read_bench")
parser.add_argument("--fixture", default="fixture-512mib.h5")
parser.add_argument("--reference", default="fixture-512mib.u16")
parser.add_argument("--output", default="native-gzip-results.json")
parser.add_argument("--repetitions", type=int, default=3)
args = parser.parse_args()

with open(args.fixture, "rb") as f:
    while f.read(8 * 1024 * 1024):
        pass
modes = [(1, 1), (2, 1), (4, 1), (4, 0)]
rows = []
for repetition in range(args.repetitions):
    order = modes[repetition % len(modes):] + modes[:repetition % len(modes)]
    for threads, io_enabled in order:
        command = [args.executable, args.fixture, args.reference, str(threads), str(io_enabled)]
        start = time.perf_counter()
        completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
        row = json.loads(completed.stdout)
        row.update(repetition=repetition, command=command,
                   complete_process_seconds=time.perf_counter() - start)
        if not row["exact_equal"]:
            raise RuntimeError("Read did not match the reference")
        rows.append(row)
        print(json.dumps(row), flush=True)

summary = []
for threads, io_enabled in modes:
    group = [r for r in rows if r["requested_threads"] == threads
             and r["io_threads_enabled"] == bool(io_enabled)]
    summary.append({
        "requested_threads": threads, "io_threads_enabled": bool(io_enabled),
        "median_read_seconds": statistics.median(r["read_seconds"] for r in group),
        "median_complete_read_seconds": statistics.median(r["complete_read_seconds"] for r in group),
        "median_complete_process_seconds": statistics.median(r["complete_process_seconds"] for r in group),
        "median_cpu_over_read_wall": statistics.median(r["read_cpu_seconds"] / r["read_seconds"] for r in group),
        "maximum_read_peak_rss_kib": max(r["read_peak_rss_kib"] for r in group),
        "all_exact_equal": all(r["exact_equal"] for r in group),
    })
result = {
    "method": "Warm filesystem cache, fresh process/file per read, 1MiB chunk cache, selection I/O disabled, 2MiB chunks",
    "executable": str(Path(args.executable).resolve()),
    "executable_sha256": hashlib.sha256(Path(args.executable).read_bytes()).hexdigest(),
    "cpu_affinity": sorted(os.sched_getaffinity(0)),
    "rows": rows, "summary": summary,
}
Path(args.output).write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps({"summary": summary}), flush=True)

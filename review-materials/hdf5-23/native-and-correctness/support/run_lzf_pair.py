"""Compare unchanged and class3-registered LZF in interleaved fresh processes."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument("--legacy-root", type=Path, default=Path("../opportunity-h5py"))
parser.add_argument("--class3-root", type=Path, default=Path("../h5py-lzf-concurrency"))
args = parser.parse_args()
legacy_root = args.legacy_root.resolve()
class3_root = args.class3_root.resolve()
executables = {"legacy": "./native_lzf_legacy", "class3": "./native_lzf_class3"}
modes = [(1, 1), (2, 1), (4, 1), (4, 0)]
with open("fixture-lzf-512mib.h5", "rb") as f:
    while f.read(8 * 1024 * 1024):
        pass
rows = []
for repetition in range(3):
    order = modes[repetition:] + modes[:repetition]
    for mode_index, (threads, enabled) in enumerate(order):
        variants = ["legacy", "class3"] if (repetition + mode_index) % 2 == 0 else ["class3", "legacy"]
        for variant in variants:
            command = [executables[variant], "fixture-lzf-512mib.h5", "fixture-512mib.u16", str(threads), str(enabled)]
            start = time.perf_counter()
            result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
            row = json.loads(result.stdout)
            row.update(variant=variant, repetition=repetition, command=command,
                       complete_process_seconds=time.perf_counter() - start)
            if not row["exact_equal"]:
                raise RuntimeError("Read did not match the reference")
            rows.append(row)
            print(json.dumps(row), flush=True)

summary = []
for variant in executables:
    for threads, enabled in modes:
        group = [r for r in rows if r["variant"] == variant and r["requested_threads"] == threads
                 and r["io_threads_enabled"] == bool(enabled)]
        summary.append({
            "variant": variant, "requested_threads": threads, "io_threads_enabled": bool(enabled),
            "median_read_seconds": statistics.median(r["read_seconds"] for r in group),
            "median_complete_read_seconds": statistics.median(r["complete_read_seconds"] for r in group),
            "median_complete_process_seconds": statistics.median(r["complete_process_seconds"] for r in group),
            "median_cpu_over_read_wall": statistics.median(r["read_cpu_seconds"] / r["read_seconds"] for r in group),
            "maximum_read_peak_rss_kib": max(r["read_peak_rss_kib"] for r in group),
            "all_exact_equal": all(r["exact_equal"] for r in group),
        })

record = {
    "method": "Cached-file decode benchmark; interleaved legacy/class3 variants, three repetitions, fresh process/file per run, 1MiB chunk cache, selection I/O disabled, 2MiB chunks",
    "cpu_affinity": sorted(os.sched_getaffinity(0)),
    "executables": {v: {"path": str(Path(p).resolve()), "sha256": hashlib.sha256(Path(p).read_bytes()).hexdigest()} for v, p in executables.items()},
    "source_files": {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in [
            legacy_root / "lzf/lzf_filter.c",
            class3_root / "lzf/lzf_filter.c",
            legacy_root / "lzf/lzf/lzf_c.c",
            legacy_root / "lzf/lzf/lzf_d.c",
        ]
    },
    "rows": rows, "summary": summary,
}
Path("native-lzf-paired-results.json").write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps({"summary": summary}), flush=True)

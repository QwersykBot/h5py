#!/usr/bin/env python3
"""Paired warm-page-cache LZF read benchmark; no build or acquisition work.

Run with the patched h5py/HDF5 2.3.0 interpreter. The same native-LZF file,
the same binary and default caches are used for pool sizes 0 and 4. Every
warmup and timed read opens and closes its own file. All exact comparisons,
pool resizing and output deallocation occur outside the reported timers.
"""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import resource
import statistics
import sys
import time

import h5py
import numpy as np


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def optional_text(path):
    try:
        return Path(path).read_text().strip()
    except OSError as error:
        return f"unavailable: {error.strerror}"


def cgroup_cpu():
    return {path: optional_text(path) for path in (
        "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu.stat",
        "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
        "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
    )}


def verify_exact(actual, reference):
    if actual.shape != reference.shape or actual.dtype != reference.dtype:
        raise AssertionError("Read shape or dtype changed")
    # Bound the temporary equality array to one frame, outside all timers.
    for index in range(reference.shape[0]):
        if not np.array_equal(actual[index], reference[index]):
            raise AssertionError(f"Exact equality failed for frame {index}")


def read_once(fixture, reference):
    before = resource.getrusage(resource.RUSAGE_SELF)
    lifecycle_cpu_start = time.process_time()
    lifecycle_start = time.perf_counter()
    with h5py.File(fixture, "r") as handle:
        dataset = handle["data"]
        read_cpu_start = time.process_time()
        read_start = time.perf_counter()
        actual = dataset[()]
        read_wall = time.perf_counter() - read_start
        read_cpu = time.process_time() - read_cpu_start
    lifecycle_wall = time.perf_counter() - lifecycle_start
    lifecycle_cpu = time.process_time() - lifecycle_cpu_start
    after = resource.getrusage(resource.RUSAGE_SELF)
    verify_exact(actual, reference)
    del actual
    return {
        "read_wall_seconds": read_wall,
        "read_cpu_seconds": read_cpu,
        "read_cpu_per_wall": read_cpu / read_wall,
        "lifecycle_wall_seconds": lifecycle_wall,
        "lifecycle_cpu_seconds": lifecycle_cpu,
        "minor_faults": after.ru_minflt - before.ru_minflt,
        "major_faults": after.ru_majflt - before.ru_majflt,
        "voluntary_context_switches": after.ru_nvcsw - before.ru_nvcsw,
        "involuntary_context_switches": after.ru_nivcsw - before.ru_nivcsw,
        "exact_equal": True,
    }


def summarize(trials, raw_nbytes):
    result = {"by_workers": {}, "paired_read_speedups_0_over_4": []}
    for workers in (0, 4):
        group = [trial for trial in trials if trial["workers"] == workers]
        wall = statistics.median(trial["read_wall_seconds"] for trial in group)
        result["by_workers"][str(workers)] = {
            "median_read_wall_seconds": wall,
            "median_read_cpu_seconds": statistics.median(
                trial["read_cpu_seconds"] for trial in group),
            "median_read_cpu_per_wall": statistics.median(
                trial["read_cpu_per_wall"] for trial in group),
            "median_lifecycle_wall_seconds": statistics.median(
                trial["lifecycle_wall_seconds"] for trial in group),
            "raw_mib_per_second_at_median_wall": raw_nbytes / 1024**2 / wall,
        }
    for pair in sorted({trial["pair"] for trial in trials}):
        by_workers = {trial["workers"]: trial for trial in trials
                      if trial["pair"] == pair}
        result["paired_read_speedups_0_over_4"].append(
            by_workers[0]["read_wall_seconds"] / by_workers[4]["read_wall_seconds"])
    ratios = result["paired_read_speedups_0_over_4"]
    result["median_paired_read_speedup"] = statistics.median(ratios)
    result["paired_speedup_min_max"] = [min(ratios), max(ratios)]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build-label", required=True,
                        help="Exact patch/source/build receipt identifier")
    parser.add_argument("--pairs", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20261126)
    args = parser.parse_args()
    if args.pairs < 2 or args.pairs % 2:
        parser.error("--pairs must be a positive even integer of at least 2")
    if args.output.exists():
        parser.error("Output exists; choose a new path to preserve earlier evidence")
    if tuple(h5py.h5.get_libversion()) != (2, 3, 0):
        parser.error("Use the intended HDF5 2.3.0 binary")
    if not getattr(h5py.get_config(), "internal_threads", False):
        parser.error("Patched h5py internal-thread API is unavailable")
    if not hasattr(h5py, "set_internal_threads"):
        parser.error("Patched high-level set_internal_threads API is unavailable")
    transfer = h5py.h5p.create(h5py.h5p.DATASET_XFER)
    default_io_threads = bool(transfer.get_io_threads())
    transfer.close()
    if not default_io_threads:
        parser.error("Unexpected default: DXPL does not permit internal threads")

    data_dir = args.data_dir.resolve()
    provenance = json.loads((data_dir / "fixture_provenance.json").read_text())
    fixture = data_dir / provenance["fixture_file"]
    reference_path = data_dir / provenance["reference_file"]
    for path, key in ((fixture, "fixture_file_sha256"),
                      (reference_path, "reference_file_sha256")):
        if sha256(path) != provenance[key]:
            raise AssertionError(f"Input checksum failed: {path}")
    reference = np.load(reference_path, mmap_mode="r", allow_pickle=False)
    if reference.shape != (100, 2167, 2070) or reference.dtype != np.dtype("<u2"):
        raise AssertionError("Unexpected ESRF every-tenth-frame reference")
    h5py.set_internal_threads(0)
    with h5py.File(fixture, "r") as handle:
        dataset = handle["data"]
        if (dataset.shape != reference.shape or dataset.dtype != reference.dtype
                or dataset.chunks != (1, 2167, 2070)
                or dataset.compression != "lzf" or dataset.shuffle
                or dataset.fletcher32 or dataset.scaleoffset is not None):
            raise AssertionError("Fixture differs from the published LZF settings")
        dcpl = dataset.id.get_create_plist()
        if dcpl.get_nfilters() != 1 or dcpl.get_filter(0)[0] != h5py.h5z.FILTER_LZF:
            raise AssertionError("Unexpected extra or substituted filter")
        dcpl.close()
        fixture_info = {
            "driver": handle.driver,
            "file_cache": handle.id.get_access_plist().get_cache(),
            "dataset_chunk_cache": dataset.id.get_access_plist().get_chunk_cache(),
            "storage_bytes": dataset.id.get_storage_size(),
            "chunk_filter_masks": [dataset.id.get_chunk_info(i).filter_mask
                                   for i in range(dataset.id.get_num_chunks())],
        }
        if handle.driver != "sec2":
            raise AssertionError("Expected default Linux sec2 pathname driver")

    # Exactly half of the adjacent pairs start in each condition.
    orders = [(0, 4)] * (args.pairs // 2) + [(4, 0)] * (args.pairs // 2)
    random.Random(args.seed).shuffle(orders)
    report = {
        "status": "running", "build_label": args.build_label,
        "benchmark_sha256": sha256(Path(__file__).resolve()),
        "command": sys.argv, "python_executable": sys.executable,
        "python": sys.version, "platform": platform.platform(),
        "h5py_path": h5py.__file__, "h5py_version_info": str(h5py.version.info),
        "numpy": np.__version__, "default_dxpl_io_threads": default_io_threads,
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "proc_self_cgroup": optional_text("/proc/self/cgroup"),
        "cgroup_cpu_before": cgroup_cpu(),
        "thread_environment": {key: os.environ.get(key) for key in
                               ("OMP_NUM_THREADS", "OPENMP_NUM_THREADS",
                                "BLOSC_NTHREADS", "MALLOC_ARENA_MAX")},
        "fixture_path": str(fixture), "fixture": fixture_info,
        "source_provenance": provenance, "seed": args.seed, "orders": orders,
        "cache_policy": "OS page cache warmed by one exact full read before each trial; every read uses a fresh, fully closed HDF5 handle; default HDF5 caches",
        "timer_scope": "read=dataset[()]; lifecycle=file open, dataset lookup, read, file close; both exclude pool resizing, verification and result release",
        "trials": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(report, indent=2) + "\n")
        temporary.replace(args.output)

    save()
    try:
        for pair, order in enumerate(orders):
            for position, workers in enumerate(order):
                h5py.set_internal_threads(workers)
                warmup = read_once(fixture, reference)
                gc.collect()
                trial = read_once(fixture, reference)
                trial.update(pair=pair, position=position, workers=workers,
                             warmup_read_wall_seconds=warmup["read_wall_seconds"])
                report["trials"].append(trial)
                save()
                print(json.dumps(trial), flush=True)
        report["summary"] = summarize(report["trials"], reference.nbytes)
        report["status"] = "complete"
    except BaseException as error:
        report["status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        h5py.set_internal_threads(0)
        report["cgroup_cpu_after"] = cgroup_cpu()
        save()
    print(json.dumps(report["summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()

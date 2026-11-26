"""Bounded validation of PR 2997 plus the LZF class-3 registration change.

Run with an interpreter containing the built h5py dependencies and select the
combined worktree with --h5py-root. The controller prepends that path to each
worker's PYTHONPATH. It imports no h5py and executes each test in a fresh
process, with an outer deadline. No repository files are changed. --small-only
does not need the large fixture files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time


BASE = Path(__file__).resolve().parent
DEFAULT_H5PY_ROOT = BASE.parent / "h5py-pr2997-validation"


def imports(h5py_root):
    import h5py
    import numpy as np

    source = Path(h5py.__file__).resolve()
    assert source.is_relative_to(h5py_root), source
    assert h5py.version.hdf5_version_tuple == (2, 3, 0), h5py.version.info
    assert h5py.get_config().internal_threads
    return h5py, np


def versions(h5py, np):
    return {
        "h5py": h5py.__version__,
        "hdf5": h5py.version.hdf5_version,
        "numpy": np.__version__,
        "python": sys.version,
        "h5py_module": h5py.__file__,
        "internal_threads_available": h5py.get_config().internal_threads,
    }


def references(np):
    r, c = np.indices((73, 91), dtype=np.uint32)
    ragged = ((r // 3) * 51 + (c // 4) * 7 + (r + c) % 5).astype("uint16")
    sparse = np.full((91, 113), 12345, dtype="uint16")
    sparse[2:11, 3:19] = np.arange(9 * 16, dtype="uint16").reshape(9, 16)
    sparse[65:83, 85:105] = (
        np.arange(18 * 20, dtype="uint16").reshape(18, 20) + 2000
    )
    unallocated = np.full((37, 41), -7, dtype="int16")
    return {"ragged": ragged, "sparse": sparse, "unallocated": unallocated}


def create_small(h5py_root, fixture_dir):
    h5py, np = imports(h5py_root)
    arrays = references(np)
    small_file = fixture_dir / "python-validation" / "small-lzf.h5"
    small_file.parent.mkdir(parents=True, exist_ok=True)
    h5py.set_internal_threads(0)
    with h5py.File(small_file, "w") as f:
        f.create_dataset("ragged", data=arrays["ragged"], chunks=(16, 17),
                         compression="lzf", shuffle=True)
        d = f.create_dataset("sparse", shape=arrays["sparse"].shape,
                             dtype="uint16", chunks=(16, 17),
                             compression="lzf", shuffle=True, fillvalue=12345)
        d[2:11, 3:19] = arrays["sparse"][2:11, 3:19]
        d[65:83, 85:105] = arrays["sparse"][65:83, 85:105]
        f.create_dataset("unallocated", shape=arrays["unallocated"].shape,
                         dtype="int16", chunks=(8, 9), compression="lzf",
                         shuffle=True, fillvalue=-7)
        f.flush()
        counts = {name: f[name].id.get_num_chunks() for name in arrays}
        assert 0 < counts["sparse"] < 6 * 7, counts
        assert counts["unallocated"] == 0, counts
    return {"stage": "create", "versions": versions(h5py, np),
            "allocated_chunks": counts, "file": str(small_file)}


def small_reads(pool, h5py_root, fixture_dir):
    h5py, np = imports(h5py_root)
    arrays = references(np)
    small_file = fixture_dir / "python-validation" / "small-lzf.h5"
    # name, dataset, selection, optional HDF5 conversion target
    cases = [
        ("ragged_full", "ragged", np.s_[:, :], None),
        ("ragged_edge", "ragged", np.s_[65:, 79:], None),
        ("ragged_stride", "ragged", np.s_[1::3, 2::4], None),
        ("ragged_scalar", "ragged", np.s_[72, 90], None),
        ("ragged_empty", "ragged", np.s_[10:10, :], None),
        ("float64_strided_conversion", "ragged", np.s_[3:71:2, 4:89:3], "float64"),
        ("int32_full_conversion", "ragged", np.s_[:, :], "int32"),
        ("sparse_full", "sparse", np.s_[:, :], None),
        ("sparse_stride", "sparse", np.s_[::3, 1::4], None),
        ("sparse_fill_only", "sparse", np.s_[32:59, 25:63], None),
        ("sparse_allocated_chunk_edges", "sparse", np.s_[63:86, 82:109], None),
        ("unallocated_full", "unallocated", np.s_[:, :], None),
    ]
    checks = []
    h5py.set_internal_threads(pool)
    try:
        for name, dataset, selection, target_dtype in cases:
            # Reopen and disable the raw chunk cache for every independent read.
            with h5py.File(small_file, "r", rdcc_nbytes=0) as f:
                ds = f[dataset]
                assert ds.compression == "lzf"
                assert ds.id.get_access_plist().get_chunk_cache()[1] == 0
                actual = (ds.astype(target_dtype)[selection]
                          if target_dtype else ds[selection])
            expected = arrays[dataset][selection]
            if target_dtype:
                expected = expected.astype(target_dtype)
            actual, expected = np.asarray(actual), np.asarray(expected)
            assert actual.shape == expected.shape, (name, actual.shape, expected.shape)
            assert actual.dtype == expected.dtype, (name, actual.dtype, expected.dtype)
            assert np.array_equal(actual, expected), name
            checks.append({"name": name, "shape": list(actual.shape),
                           "dtype": str(actual.dtype), "exact_equal": True,
                           "sha256": hashlib.sha256(actual.tobytes()).hexdigest()})
    finally:
        h5py.set_internal_threads(0)
    return {"stage": "small", "pool": pool, "versions": versions(h5py, np),
            "case_count": len(checks), "cases": checks, "all_exact_equal": True,
            "maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def large_read(pool, h5py_root, fixture_dir):
    h5py, np = imports(h5py_root)
    large_file = fixture_dir / "fixture-lzf-512mib.h5"
    raw_file = fixture_dir / "fixture-512mib.u16"
    complete_start = time.perf_counter()
    h5py.set_internal_threads(pool)
    try:
        with h5py.File(large_file, "r", rdcc_nbytes=0) as f:
            ds = f["data"]
            assert ds.shape == (256, 1024, 1024), ds.shape
            assert ds.dtype == np.dtype("uint16"), ds.dtype
            assert ds.compression == "lzf", ds.compression
            assert ds.id.get_access_plist().get_chunk_cache()[1] == 0
            read_start = time.perf_counter()
            cpu_start = time.process_time()
            # Ordinary high-level read: no private DXPL or selection-I/O changes.
            actual = ds[...]
            read_cpu_seconds = time.process_time() - cpu_start
            read_seconds = time.perf_counter() - read_start
    finally:
        h5py.set_internal_threads(0)
    complete_read_seconds = time.perf_counter() - complete_start
    read_peak_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    verify_start = time.perf_counter()
    reference = np.memmap(raw_file, dtype="<u2", mode="r", shape=actual.shape)
    for frame in range(actual.shape[0]):
        assert np.array_equal(actual[frame], reference[frame]), frame
    verification_seconds = time.perf_counter() - verify_start
    return {
        "stage": "large", "pool": pool, "versions": versions(h5py, np),
        "shape": list(actual.shape), "dtype": str(actual.dtype),
        "decoded_bytes": actual.nbytes, "file_bytes": large_file.stat().st_size,
        "read_seconds": read_seconds,
        "read_cpu_seconds": read_cpu_seconds,
        "read_cpu_to_wall_ratio": read_cpu_seconds / read_seconds,
        "complete_read_seconds": complete_read_seconds,
        "read_peak_rss_kib": read_peak_rss_kib,
        "verification_seconds": verification_seconds,
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "exact_equal": True,
    }


def controller(args):
    outputs = args.fixture_dir / "python-validation"
    outputs.mkdir(parents=True, exist_ok=True)
    records = []
    worker_env = os.environ.copy()
    pythonpath = [str(args.h5py_root)]
    if worker_env.get("PYTHONPATH"):
        pythonpath.append(worker_env["PYTHONPATH"])
    worker_env["PYTHONPATH"] = os.pathsep.join(pythonpath)

    def run(stage, pool=0):
        command = [sys.executable, str(Path(__file__).resolve()), "--worker", stage,
                   "--pool", str(pool), "--h5py-root", str(args.h5py_root),
                   "--fixture-dir", str(args.fixture_dir)]
        start = time.perf_counter()
        try:
            process = subprocess.run(command, text=True, capture_output=True,
                                     timeout=args.timeout_s, check=False, env=worker_env)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{stage}, pool={pool}: outer deadline expired") from exc
        wall = time.perf_counter() - start
        label = f"{stage}-pool{pool}"
        (outputs / f"{label}.stdout").write_text(process.stdout)
        (outputs / f"{label}.stderr").write_text(process.stderr)
        if process.returncode:
            raise RuntimeError(f"{label} failed ({process.returncode}): {process.stderr}")
        record = json.loads(process.stdout)
        record.update(command=command, process_wall_seconds=wall)
        records.append(record)
        print(json.dumps({"stage": stage, "pool": pool,
                          "process_wall_seconds": wall, "status": "PASS"}), flush=True)

    if args.mode in {"all", "small"}:
        run("create")
        run("small", 0)
        run("small", 4)
        assert records[-2]["cases"] == records[-1]["cases"]
    if args.mode in {"all", "large"}:
        # Intentional cached-file decode measurement; do not evict system caches.
        with (args.fixture_dir / "fixture-lzf-512mib.h5").open("rb") as fixture:
            while fixture.read(8 * 1024 * 1024):
                pass
        run("large", 0)
        run("large", 4)
    result = {
        "scope": "combined PR 2997 binding and bundled LZF class-3 registration",
        "script": str(Path(__file__).resolve()),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "pythonpath": worker_env["PYTHONPATH"],
        "h5py_root": str(args.h5py_root),
        "fixture_dir": str(args.fixture_dir),
        "cpu_affinity_count": len(os.sched_getaffinity(0)),
        "outer_timeout_seconds_per_worker": args.timeout_s,
        "records": records,
        "notes": [
            "Each worker is a fresh process; controller never imports h5py.",
            "Every small read closes/reopens the file and disables raw chunk caching.",
            "Large read is ordinary dset[...] with raw chunk cache disabled.",
            "Large fixture is warmed in the OS page cache before the one-pair comparison.",
            "complete_read_seconds includes pool setup/teardown and file open/read/close, not imports or verification.",
            "process_wall_seconds includes interpreter startup, imports, read, verification, and process shutdown.",
            "read_peak_rss_kib is before mapping the raw verification reference; process_peak_rss_kib includes it.",
            "One pair only; this confirms the high-level path, not a precision performance estimate.",
        ],
    }
    large = [r for r in records if r["stage"] == "large"]
    if len(large) == 2:
        result["observed_complete_read_speedup_4_over_0"] = (
            large[0]["complete_read_seconds"] / large[1]["complete_read_seconds"]
        )
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Receipt: {args.output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("all", "small", "large"), default="all")
    parser.add_argument("--small-only", action="store_true",
                        help="Run correctness cases only; alias for --mode small.")
    parser.add_argument("--h5py-root", type=Path, default=DEFAULT_H5PY_ROOT,
                        help="Root containing the built h5py package (prepended to worker PYTHONPATH).")
    parser.add_argument("--fixture-dir", type=Path, default=BASE,
                        help="Directory containing the large fixture files and receiving small fixtures/logs.")
    parser.add_argument("--worker", choices=("create", "small", "large"))
    parser.add_argument("--pool", type=int, choices=(0, 4), default=0)
    parser.add_argument("--timeout-s", type=float, default=30)
    parser.add_argument("--output", type=Path,
                        help="Receipt destination; default: FIXTURE_DIR/python-validation-rerun-results.json.")
    args = parser.parse_args()
    if args.small_only:
        if args.mode == "large":
            parser.error("--small-only cannot be combined with --mode large")
        args.mode = "small"
    args.h5py_root = args.h5py_root.expanduser().resolve()
    args.fixture_dir = args.fixture_dir.expanduser().resolve()
    if args.output is None:
        args.output = args.fixture_dir / "python-validation-rerun-results.json"
    if args.worker:
        action = {
            "create": lambda: create_small(args.h5py_root, args.fixture_dir),
            "small": lambda: small_reads(args.pool, args.h5py_root, args.fixture_dir),
            "large": lambda: large_read(args.pool, args.h5py_root, args.fixture_dir),
        }[args.worker]
        print(json.dumps(action()))
    else:
        controller(args)


if __name__ == "__main__":
    main()

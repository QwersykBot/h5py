# Independent review: ESRF HUG2023 native-LZF read benchmark

## Scope and primary result

Use the same patched h5py/HDF5 2.3.0 binary and the same immutable native-LZF
fixture for global pool settings 0 and 4. The primary outcome is the median
within-pair ratio `read_wall_0 / read_wall_4`, with every raw timing retained.
This evaluates an opt-in setting on one published real diffraction workload.
It cannot establish a universal default, cold-storage throughput, or the
performance of the original Bitshuffle-compressed source file.

The pinned ESRF source selects `/entry/data/data[::10]`, uses one full frame per
chunk, and times **one full-array `dataset[()]` call**. It does not loop over
individual frames during the read benchmark. A frame-by-frame run would be a
separate application variant, appropriate only to investigate a specific
remaining question after the primary result. No such sweep is in this script.

Source: [ESRF HUG2023 benchmark, pinned revision](https://github.com/silx-kit/hdf5plugin/blob/00a289d333d1f3f48f37ea3fc2bda4cc9c193d0c/doc/hdf5plugin_EuropeanHUG2023/benchmark.py).

## Reproducible inputs

The original public file is 1,150,542,778 bytes, with SHA-256
`1bfdaf688ea82cc42be8886d9d3820827e483efa88f1a050cb40195440ae293a`.
The selected array is shape `(100, 2167, 2070)`, dtype `<u2`, 897,138,000
uncompressed bytes. Its raw-array SHA-256 is
`55be6af9d83beeba8744fa9dea12a294b302866507a7b63405afd1255982e4c7`.
These observations come from the local full-file acquisition and
`data/fixture_provenance.json`, not from an independent checksum published by
ESRF. The reproducibility packet should preserve that distinction.

The source uses filter 32008, Bitshuffle. Re-encoding with native LZF, one frame
per chunk, no shuffle and no Fletcher32 matches the pinned LZF benchmark's
settings. The prepared fixture has 276,587,118 bytes of compressed chunk
storage, and all 100 chunk filter masks are zero. There are no skipped LZF
chunks in this fixture. Generation used h5py 3.16.0/HDF5 2.0.0; keeping that
single fixture fixed across both read conditions removes encoding-version
differences from the comparison. The benchmark script verifies fixture and
reference file hashes before measuring.

Source: [original ESRF measurement file](https://www.silx.org/pub/pyFAI/pyFAI_UM_2020/data_ID13/kevlar.h5).

## Confounds that would change the interpretation

1. **Wrong build or filter flags.** PR2997 supplies the Python API, but an API
   call alone does not prove worker eligibility. HDF5 also checks whether the
   driver and every filter may re-enter the library. Keep the actual patched
   build receipt, shared-library checksum, h5py revision, and LZF registration
   patch with the results. The script records interpreter/module paths and
   runtime versions and fails if the expected API or HDF5 2.3.0 is absent. It
   does not independently certify the build's non-threadsafe configuration.
2. **Pool changes or lazy initialization in the timer.** HDF5 pool resizing
   destroys/recreates threads. Set the pool outside both timers, and perform
   one exact, unmeasured full read before each trial. HDF5 2.3.0 creates a pool
   only for counts above one; four means four workers in addition to the main
   thread. This comparison measures established read throughput and excludes
   the cost of choosing a setting.
3. **Different cache layers.** Fully close every file and dataset before the
   next read, including warmups. Reopening while another handle remains live
   can preserve HDF5 state. Leave raw chunk-cache defaults unchanged and
   record the actual file and dataset cache values. Warm the OS page cache
   before every measured trial. Describe results as warm-page-cache reads,
   and record the filesystem location. The upstream used `/dev/shm`; a warm
   ordinary file is a declared adaptation, not a cold-disk measurement.
4. **Frame size versus cache.** A frame is 8,971,380 bytes (8.56 MiB), slightly
   larger than the 8 MiB default described in PR2997. Its chunk-fit restriction
   is explicitly for *unfiltered* datasets. Do not enlarge the cache for LZF
   on that assumption. An uncompressed control would require a separate
   analysis and might not enter the same worker path.
5. **Shared-host capacity.** Affinity is not a guarantee of available CPU
   capacity. Record cgroup quota/throttling if exposed; this environment's
   standard cgroup controller files were unavailable during review. Report
   CPU seconds alongside wall seconds. Process CPU time includes the C worker
   threads and helps distinguish concurrent work from a cache-only gain,
   although it does not prove which internal function ran concurrently.
6. **Allocation and timing boundaries.** Preserve `dataset[()]`, including
   its output allocation. A preallocated `read_direct` would answer a different
   question. The original script discards the result inside its timed
   expression. This script retains it for exact verification, then releases
   it outside timing; disclose that small boundary difference. Report the
   inner read separately from file-open/lookup/read/close lifecycle time.
   Neither metric includes exact verification, pool changes or result release.
7. **Order, memory and correctness.** Use an even number of adjacent pairs,
   half in each order, shuffled by a recorded seed. Each mode gets its own
   same-mode warmup. Compare every output exactly against all source frames,
   outside timing and one frame at a time to bound comparison temporaries.
   Retain raw order, page faults and context switches. Do not interpret the
   range of ten paired observations as a confidence interval or infer broad
   scaling from a single host. A negative result remains a valid outcome.

API and implementation sources:

- [h5py PR2997](https://github.com/h5py/h5py/pull/2997), reviewed head
  `42acd55a12149d722467b4f640c9fc65c16281d2`.
- [PR thread documentation at that head](https://github.com/h5py/h5py/blob/42acd55a12149d722467b4f640c9fc65c16281d2/docs/threads.rst).
  Its assertion that reads remain serialized is stale relative to the HDF5
  2.3.0 implementation and is the subject of the patch being evaluated.
- [HDF5 2.3.0 chunk reads](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Dchunk.c):
  `H5D__chunk_may_use_threading` checks eligibility; the worker releases the
  internal mutex around the filter pipeline. It still serializes raw VFD
  reads and the final data scatter, which can bound the achievable speedup.
- [HDF5 2.3.0 pool control](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5TS.c).

## Running the bounded experiment

After `prepare_fixture.py` finishes, use the interpreter built from the
provided patch packet, not the acquisition virtual environment:

```sh
/path/to/patched/python review/benchmark_full_read.py \
  --data-dir data \
  --output review/full_read_seed20261126.json \
  --build-label 'exact build receipt and patch identifiers' \
  --pairs 10 --seed 20261126
```

The script neither builds software nor changes the fixture. It refuses to
overwrite an earlier output. It records partial raw results after each trial,
leaves a failure marker if a read or equality check fails, and returns the
global pool to zero on exit. Before considering additional workloads, inspect
the paired result, exact-equality outcomes, CPU/wall relationship and fault
counts. That is sufficient for the present question.

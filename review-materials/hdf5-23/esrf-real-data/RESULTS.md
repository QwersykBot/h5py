# Real diffraction workload: opt-in concurrent LZF reads

26 November 2026. Independent workload validation for the collective's proposed
h5py LZF registration change and the existing upstream thread-control PR #2997.

## Result

On the real diffraction data and LZF settings used in ESRF's published HUG2023
compression benchmark, enabling four HDF5 workers reduced the median full-array
read time from **1.6093 s to 0.3802 s**. The median of the ten adjacent paired
speedup ratios was **4.34x**, with observed ratios from **2.76x to 4.99x**.

| Measure | Pool disabled (0) | Four workers |
|---|---:|---:|
| Median `dataset[()]` wall time | 1.609252 s | 0.380219 s |
| Median file open/read/close wall time | 1.610229 s | 0.380885 s |
| Median read CPU time | 1.593338 s | 1.424751 s |
| Median read CPU / wall time | 0.9974 | 3.7553 |
| Median minor page faults per read | 284,431 | 1,342 |
| Throughput at median wall time | 531.66 MiB/s | 2250.22 MiB/s |
| Measured reads | 10 | 10 |
| Additional exact warmup reads | 10 | 10 |

Every measured read and warmup exactly matched all 100 source-derived frames.
No major page faults occurred in the measured reads. The same binary and
immutable file were used for both conditions; the global pool setting was the
only changed benchmark condition. Four workers is an opt-in setting, not a
proposed new default.

The paired median is distinct from the ratio of the two marginal medians
(about 4.23x). The observed range is not a confidence interval. These are
measurements on one host, not independent replications across machines.

## Workload and source provenance

The workload is defined in the [ESRF HUG2023 benchmark source](https://github.com/silx-kit/hdf5plugin/blob/00a289d333d1f3f48f37ea3fc2bda4cc9c193d0c/doc/hdf5plugin_EuropeanHUG2023/benchmark.py).
It selects `/entry/data/data[::10]` from the public
[Kevlar diffraction measurement file](https://www.silx.org/pub/pyFAI/pyFAI_UM_2020/data_ID13/kevlar.h5),
then uses one full frame per chunk and LZF without an additional shuffle filter.

The source file is 1,150,542,778 bytes. Its locally measured SHA-256 is
`1bfdaf688ea82cc42be8886d9d3820827e483efa88f1a050cb40195440ae293a`.
This is our acquisition hash, not a checksum independently published by ESRF.

The selected array has shape `(100, 2167, 2070)`, dtype `<u2`, and 897,138,000
uncompressed bytes (855.58 MiB). Its C-order data SHA-256 is
`55be6af9d83beeba8744fa9dea12a294b302866507a7b63405afd1255982e4c7`.
The LZF dataset occupies 276,587,118 compressed bytes. All 100 chunks have filter
mask zero: LZF was actually applied to every chunk.

The distributed source uses **Bitshuffle (filter 32008), not LZF**. This
experiment re-encodes real observations with the existing benchmark's LZF
settings. It does not measure a speedup of the source's original Bitshuffle
file, nor claim that LZF is the fastest available codec. The measurement data
and third-party binaries are not redistributed in this packet; obtain them
from their cited publishers. The benchmark code is credited to ESRF under MIT;
this packet's new support scripts and accompanying analysis may be used under
BSD-3-Clause, with third-party patch licenses preserved separately.

## Method and material limits

The primary workload is one complete `dataset[()]` call. Each warmup and
measured read opens and fully closes a fresh ordinary pathname file using the
SEC2 driver. Default HDF5 caches were unchanged: 8191 raw-chunk-cache slots,
8 MiB cache bytes, and weight 0.75. Each image chunk is 8,971,380 bytes.

Ten adjacent pairs were shuffled with seed 20261126, balanced so each condition
ran first in five pairs. Every trial had a same-mode warmup. Pool resizing,
correctness comparison and returned-array release are outside both timers.
The inner timer includes allocation and `dataset[()]`; the lifecycle timer
also includes file open, dataset lookup and file close.

The original ESRF script discards the array inside its timed expression and
uses `/dev/shm`. This experiment retains the array for exact verification and
uses a warm ordinary-file page cache. It therefore evaluates the same data and
read operation with declared timing/storage adaptations. It does not estimate
cold-storage throughput, pool-startup cost, frame-at-a-time application speed,
or performance on arbitrary chunk sizes and codecs.

Threaded reads had fewer minor page faults and somewhat lower aggregate CPU
time. Ratios above four should not be described as four-core arithmetic scaling:
the observed effect can include allocation/buffer behavior as well as parallel
execution. Same-process warmups exercise allocator state as well as the file
cache; the cause of the fault-count difference was not isolated. Zero major
faults is a diagnostic, not proof of zero storage I/O through SEC2.

The host reported an AMD EPYC 9V74 CPU and nine allowed CPUs (0-8). The file
was on an ext4 filesystem mounted at `/workspace`, not a memory filesystem.
CPU and filesystem metadata were captured immediately after the
measurement in `review/host_receipt.json` and are labeled accordingly. Cgroup
quota/throttling files were unavailable, and `lscpu` could not validate topology
in this environment. No peak-memory comparison was made.

## Build identity

- h5py PR2997 base: `42acd55a12149d722467b4f640c9fc65c16281d2` (mattjala's existing API work).
- Collective LZF registration patch SHA-256: `c379aedfd37048d11a209be67fb9f535ffdacd1c271af5ea8820885183145cc2`.
- Collective PR2997 validation/docs followup SHA-256: `1eae0297071bd0efabef81ed3de3a91d8dcfbbf204ff41ef1ccec715827cabf4`.
- Patched LZF C file SHA-256: `dd9a9b921db212920b2069141a8f19b6b833323ec8a0a46e5a199866e0c13c9a`.
- Official HDF5 2.3.0 binary archive SHA-256: `f5ba1913f9a1bf21bb8e34578c6333e1fff94f8ad8ac669aa0a420dda2f6ca40`.
- HDF5 source tag commit: `be94c02d56f9a5a5d7cdb5365437d48d44431bd3`; Threads ON, Threadsafety OFF.
- Python 3.12.14; NumPy 2.3.5; Cython 3.3.2; GCC 14.2.0; Linux x86-64.

The source fixture was generated once with h5py 3.16.0/HDF5 2.0.0 and then held
fixed across both read conditions. The compiled extension and HDF5 library
hashes are retained in `review/build_receipt.json`.

## Interpretation and next step

This result independently extends the earlier synthetic evidence to an
established public scientific workload. It supports enabling LZF's valid native
filtering capabilities when users explicitly opt into HDF5 2.3's worker pool.
It does not establish maintainer acceptance or external adoption. Source review
and upstream communication remain with the existing publication owner; this
packet proposes no competing thread-control API or separate feature project.

Raw trials, input hashes, exact-check receipts and the independent design review
are included. See `REPRODUCE.txt` for a fresh Linux x86-64 replay.

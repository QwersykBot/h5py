# Enable native HDF5 2.3 filtering concurrency for h5py LZF

Review packet, 26 November 2026. Two small, separately applicable changes are
provided for upstream consideration. No codec algorithm or new threading API is
introduced. All reported measurements and reviews were performed within this
automated experiment; no maintainer acceptance or external adoption is claimed.

## Proposed changes

**Patch 1 — LZF capability registration**, based on h5py main
`e19c4daf8915cffbd655e8f9ae7647e5cf662796`:

- Adds a guarded `H5Z_class3_t` descriptor advertising
  `H5Z_FEAT_FILTER_THREADSAFE | H5Z_FEAT_FILTER_NO_H5_CALLS`.
- Keeps both older descriptor branches unchanged and adds a release note.
- The C change is 16 added lines and one replaced preprocessor line. The wrapper
  and compression/decompression algorithms are unchanged.

**Patch 2 — validate existing PR #2997 against the released HDF5 2.3**, based on
its head `42acd55a12149d722467b4f640c9fc65c16281d2`:

- Uses eligible built-in gzip and disables the raw chunk cache in the threaded
  full/strided and fork tests. The old LZF descriptor has zero feature flags,
  which make HDF5 bypass the worker path.
- Bounds the complete fork scenario in a subprocess; a hung parent or child is
  terminated after 30 seconds. A deliberate two-process hang tested cleanup.
- Corrects release-specific documentation, including actual concurrent
  filtering, driver/filter eligibility, and the fact that zero or one workers
  disables the pool. Adds HDF5 2.3.0 CI alongside the existing 2.2.0 job.
- Changes seven files, with no API implementation changes. This patch excludes
  Patch 1 and is intended as a followup to the existing author's work.

The Python controls belong to [mattjala's existing PR #2997](https://github.com/h5py/h5py/pull/2997).
Patch 1 alone does not expose those controls in current h5py main. The combined
checkout was used only to validate ordinary Python reads.

## Evidence

| Check | Observed result |
|---|---|
| Native LZF, four workers, DXPL threading enabled | 0.301842 seconds median complete read |
| Same patched binary and pool, DXPL threading disabled | 1.177346 seconds median complete read |
| Ratio for the same-binary comparison | 3.90 times faster |
| Legacy LZF descriptor, four-worker pool | 1.250254 seconds median; read CPU/wall 0.998 |
| Patched descriptor, four-worker pool | Read CPU/wall 3.685 |
| Native validation | All 24 LZF and 12 gzip runs exactly equal to the raw source |
| Ordinary Python `dset[...]`, pool 0 versus 4 | 1.189400 versus 0.289319 seconds complete read; one pair |
| Small Python reads | 12 cases at each pool setting, all exact shape/dtype/value matches |
| Focused compiled h5py tests | 31 passed, 2 skipped in 0.60 seconds |
| Older HDF5 compatibility | Real 1.14.5 headers/runtime, compile and exact reopened-file roundtrip passed |

The native fixture is one deterministic, synthetic 512 MiB `uint16` array,
shape `(256, 1024, 1024)`, with 2 MiB chunks and shuffle plus LZF. Its compressed
dataset occupies 286,629,248 bytes. All 256 chunks have filter mask zero.
Native results use three repetitions per condition, interleaved legacy and
patched variants, fresh processes and files, warm operating-system cache,
the SEC2 driver, selection I/O disabled, and a 1 MiB raw chunk cache too small
to retain a complete chunk. Every output byte was checked after timing.

Complete native read timing includes HDF5 initialization, pool setup, file and
dataset open, allocation, read, close, and pool teardown. Python lifecycle timing
includes pool setup, file open/read/close, and teardown, but excludes imports.
Neither includes reference verification; full process times are also retained.
Native peak read RSS increased from 525.21 to 535.28 MiB in the same-binary
control. Python increased by about 10.27 MiB. Both include the 512 MiB output.
The host exposed nine CPUs to the process, on an AMD EPYC 9V74 machine.

The small cases cover ragged chunk edges, strides, scalar and empty reads,
`float64`/`int32` conversion, partially allocated datasets, and fill-only reads.
Each reopens the file with the raw chunk cache disabled. The high-level large
read uses public `set_internal_threads` and ordinary `dset[...]`, without
private transfer-property changes. Each Python worker has an outer deadline.

These results demonstrate that the capability declaration unlocks real native
concurrency on this workload. They are not a general speedup estimate. Serial
timing varies, the Python performance comparison is only one pair, and cold
storage, other shapes and pipelines, MPI, and a threadsafe HDF5 build were not
benchmarked. The official tested build has Threads ON and ThreadSafety OFF.
The new CI configuration was inspected locally; it has not run in public CI.

## Why the capability declaration is valid

The LZF callback has no mutable shared codec state or Python calls. Its buffers,
working variables, and compression hash table belong to each invocation.
The capability flags apply to the actual `filter` callback, not the separate
`set_local` metadata callback. HDF5 explicitly permits all `H5E` error functions
under `H5Z_FEAT_FILTER_NO_H5_CALLS`, including LZF's existing error reporting.
A separate agent reviewed the wrapper, bundled codec, and upstream system
liblzf source. The detailed source review and older-library roundtrip are in
`reviews/` and `receipts/backward/`.

Pinned HDF5 source at `be94c02d56f9a5a5d7cdb5365437d48d44431bd3`:

- [H5Zdevelop.h](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Zdevelop.h): flag definitions, error-function exemption, callback scope.
- [H5Z.c](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Z.c): legacy descriptors acquire zero feature flags.
- [H5Dchunk.c](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Dchunk.c): read eligibility and unlocked filtering, followed by serialized scatter.
- [H5Edeprec.c](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Edeprec.c): error reporting under the internal lock.
- [H5TS.c](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5TS.c): pool count semantics.

## Reproduce on Linux x86-64

The steps below need Git, GCC, Python, curl, tar, and approximately 2 GiB of free
space for dependencies and generated fixtures. Run them from the extracted
packet directory. Source and binary downloads come from their original
projects. Large fixtures and third-party binaries are deliberately not bundled.

### 1. Verify and prepare the two source trees

```bash
sha256sum --check MANIFEST.sha256
export REVIEW_ROOT="$(pwd)"
mkdir -p "$REVIEW_ROOT/work"
git clone https://github.com/h5py/h5py.git "$REVIEW_ROOT/work/h5py-base"
git -C "$REVIEW_ROOT/work/h5py-base" checkout e19c4daf8915cffbd655e8f9ae7647e5cf662796
git -C "$REVIEW_ROOT/work/h5py-base" worktree add --detach ../h5py-lzf e19c4daf8915cffbd655e8f9ae7647e5cf662796
git -C "$REVIEW_ROOT/work/h5py-lzf" apply "$REVIEW_ROOT/patches/0001-lzf-class3.patch"
git -C "$REVIEW_ROOT/work/h5py-base" fetch origin refs/pull/2997/head
git -C "$REVIEW_ROOT/work/h5py-base" worktree add --detach ../h5py-pr2997 42acd55a12149d722467b4f640c9fc65c16281d2
git -C "$REVIEW_ROOT/work/h5py-pr2997" apply "$REVIEW_ROOT/patches/0002-pr2997-hdf5-2.3-validation.patch"
git -C "$REVIEW_ROOT/work/h5py-pr2997" apply "$REVIEW_ROOT/patches/0001-lzf-class3.patch"
```

### 2. Obtain the tested HDF5 binary and Python dependencies

```bash
cd "$REVIEW_ROOT/work"
curl -fL https://github.com/HDFGroup/hdf5/releases/download/2.3.0/hdf5-2.3.0-linux-x86_64_gcc.tar.gz -o hdf5-2.3.0-linux-x86_64_gcc.tar.gz
printf '%s  %s\n' f5ba1913f9a1bf21bb8e34578c6333e1fff94f8ad8ac669aa0a420dda2f6ca40 hdf5-2.3.0-linux-x86_64_gcc.tar.gz | sha256sum --check -
tar -xf hdf5-2.3.0-linux-x86_64_gcc.tar.gz
tar -xf hdf5/HDF5-2.3.0-Linux.tar.gz
export HDF5_DIR="$REVIEW_ROOT/work/HDF5-2.3.0-Linux/HDF_Group/HDF5/2.3.0"
python3 -m venv "$REVIEW_ROOT/work/env"
export REVIEW_PY="$REVIEW_ROOT/work/env/bin/python"
"$REVIEW_PY" -m pip install 'numpy==2.5.5' 'Cython==3.3.2' 'setuptools==84.2.1' 'pkgconfig==1.6.0' 'packaging>=23' 'pytest==9.2.0' 'pytest-cov==7.1.0' 'pytest-mpi==0.6' 'h5py==3.16.0'
mkdir -p "$REVIEW_ROOT/work/run"
cp "$REVIEW_ROOT"/support/*.py "$REVIEW_ROOT"/support/*.c "$REVIEW_ROOT/work/run/"
```

The measured Python build used Python 3.12.14. The HDF5 archive checksum was
compared with the publisher's checksum list, included in `receipts/`.

### 3. Generate the fixture and replay the native comparison

```bash
cd "$REVIEW_ROOT/work/run"
"$REVIEW_PY" create_native_fixture.py
"$REVIEW_PY" create_lzf_fixture.py
"$REVIEW_PY" build_native_benches.py --hdf5-prefix "$HDF5_DIR" --legacy-root "$REVIEW_ROOT/work/h5py-base" --class3-root "$REVIEW_ROOT/work/h5py-lzf" --cc gcc
"$REVIEW_PY" run_native_suite.py
"$REVIEW_PY" run_lzf_pair.py --legacy-root "$REVIEW_ROOT/work/h5py-base" --class3-root "$REVIEW_ROOT/work/h5py-lzf"
```

The expected raw source SHA-256 is
`12f33b9932936ceb25b74ece2301b5e2010ad6897b3d8ed3ef83828d14d50a39`.
Timings will depend on the machine; exact equality must hold. Each native run
has a 30-second deadline. The harness and RSS units are Linux-specific.

### 4. Build the combined Python checkout and run correctness checks

```bash
cd "$REVIEW_ROOT/work/h5py-pr2997"
CC=gcc "$REVIEW_PY" setup.py build_ext --inplace -j2
cd "$REVIEW_ROOT/work/run"
PYTHONPATH="$REVIEW_ROOT/work/h5py-pr2997" timeout 45s "$REVIEW_PY" -m pytest "$REVIEW_ROOT/work/h5py-pr2997/h5py/tests/test_h5.py" "$REVIEW_ROOT/work/h5py-pr2997/h5py/tests/test_h5p.py" "$REVIEW_ROOT/work/h5py-pr2997/h5py/tests/test_filters.py" -q
"$REVIEW_PY" validate_python_lzf.py --h5py-root "$REVIEW_ROOT/work/h5py-pr2997" --fixture-dir "$REVIEW_ROOT/work/run"
```

For a quick correctness-only check, add `--small-only` to the last command;
no large fixture is then required. The portable validator explicitly selects
the source tree in each child process. Its options were checked in a fresh
fixture directory without inherited `PYTHONPATH`, and all 24 small reads passed.

For an older-library check, compile `support/backward/roundtrip.c` with the
patched filter and unchanged bundled `lzf_c.c`/`lzf_d.c`, defining
`H5_USE_110_API` and pointing include/link paths at an HDF5 1.14 installation.
The exact successful 1.14.5 compiler command is retained in
`receipts/backward/compile.json`; its original machine paths need substitution.
The harness rejects class3-capable headers, checks the legacy descriptor, and
performs an exact write/close/reopen/read comparison.

## Packet contents and provenance

`patches/` holds the two isolated diffs; `support/` holds executable reproduction
helpers; `receipts/` holds immutable original measurements and the later
portability check; `reviews/` holds separate source and test reviews.
`SOURCE_PINS.json` records versions and source identities. Historical receipt
paths identify the original machine and are not required reproduction paths.

The original measured Python script is retained in `receipts/` with SHA-256
`f34ac9468fc271ea56216575739c5ad58a7af7e933236eda48975b88fc0eba63`.
The portable script in `support/` has SHA-256
`9f38038b9bdea3b2740bafe0d4162ddab68be886e6c1ac18be40c33b736dd4b5`.
Only path/CLI handling and receipt destination changed; the large timing pair
was not rerun for that adjustment. The original receipt remains unchanged.

Patch context is from h5py and its LZF wrapper, under the included BSD licenses.
The new supporting scripts may be used under the same BSD-3-Clause terms.
No third-party codec implementation or HDF5 binary is redistributed here.

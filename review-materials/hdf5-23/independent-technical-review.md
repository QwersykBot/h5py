# Independent technical review — 26 November 2026

**Conclusion:** no blocking correctness or minimality issue found in either proposed patch. This is an independent AI agent's source review, not human peer review, maintainer approval, or an independent runtime reproduction.

## Exact scope

- Patch 1: `0001-lzf-class3.patch`, SHA-256 `c379aedfd37048d11a209be67fb9f535ffdacd1c271af5ea8820885183145cc2`, against h5py `e19c4daf8915cffbd655e8f9ae7647e5cf662796`.
- Patch 2: `0002-pr2997-hdf5-2.3-validation.patch`, SHA-256 `1eae0297071bd0efabef81ed3de3a91d8dcfbbf204ff41ef1ccec715827cabf4`, against PR2997 `42acd55a12149d722467b4f640c9fc65c16281d2`.
- HDF5 release source: `be94c02d56f9a5a5d7cdb5365437d48d44431bd3`; independently confirmed as tag `2.3.0`.
- Official liblzf source: compressor revision 1.51, decompressor 1.16, private header 1.32, retrieved independently from the author's CVS service.

## Review findings

The class-3 flags apply to the filter callback, not its metadata callback. HDF5 explicitly permits all H5E calls and supplies disjoint buffers. LZF's callback, bundled codec, and reviewed ordinary upstream liblzf use per-call working state. HDF5's error entry path uses the internal mutex during concurrent sections. The explicit class-3 capability guard avoids compatibility-alias ambiguity and preserves the existing pre-2.3 branches. [Flag contract](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Zdevelop.h), [error implementation](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Edeprec.c), [official codec](https://cvs.schmorp.de/liblzf/lzf_c.c?revision=1.51&view=markup).

The follow-up's gzip pipeline, multiple chunks, and disabled chunk cache are eligible for the released worker path on the stated Linux configuration. The strided read cannot be satisfied by chunks cached by the preceding full read. The subprocess-group timeout covers both forked reads; pool-mutating tests restore the default disabled state in `finally`. The corrected documentation matches the release: at least two workers enable the pool; filter work can run concurrently while disk reads and output scattering remain serialized. [Eligibility and worker implementation](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5Dchunk.c), [pool sizing](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/src/H5TS.c).

The existing CI helper handles the plain `2.3.0` tag and enables zlib and shared libraries. HDF5 defaults threading support to ON and discovers pthreads on the added Ubuntu job; h5py probes the necessary exports. No present source configuration error requiring silent skips was found. Explicit feature assertions in that dedicated job would be optional regression hardening; none were added. [Download/build helper](https://github.com/h5py/h5py/blob/42acd55a12149d722467b4f640c9fc65c16281d2/ci/get_hdf5_if_needed.sh), [threading default](https://github.com/HDFGroup/hdf5/blob/be94c02d56f9a5a5d7cdb5365437d48d44431bd3/CMakeBuildOptions.cmake).

## Checks performed and limits

Independently fetched pinned sources; applied both patches to their separate bases; checked patch compatibility, exact file sets, reverse applicability, Python syntax, and whitespace; matched all 31 packet manifest entries and the expected patched LZF hash. Reviewed the old-header compatibility harness and supplied runtime receipts.

No compiled h5py tests, compatibility round trip, benchmarks, real-data replay, or Azure job were rerun in this review. No ThreadSafety-ON, MPI, alternative-platform, or cold-storage runtime validation is claimed. Equality tests establish data correctness, not concurrency by themselves. Runtime and performance figures belong to the original packet's explicitly scoped Linux receipts; no universal speedup or upstream acceptance is implied. No additional source/test changes or external writes were made.

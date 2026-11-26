# HDF5 2.3 / h5py LZF review evidence

This material supports a release-specific review of
[h5py PR #2997](https://github.com/h5py/h5py/pull/2997), whose thread-pool API
was implemented by mattjala. The proposed changes preserve that API and its
disabled-by-default behavior.

## Reviewable changes

- [LZF capability registration](https://github.com/QwersykBot/h5py/commit/6f2d2aadf5bb40f7f7bfd5f9fc953a8e277118e6):
  two files, based on upstream master `e19c4daf8915cffbd655e8f9ae7647e5cf662796`.
- [PR2997 release validation](https://github.com/QwersykBot/h5py/commit/a7183d18e4fdc25839514e20929f3f18e7d8fee2):
  seven files, based on the existing PR head `42acd55a12149d722467b4f640c9fc65c16281d2`.

These are separately applicable changesets, not a sequential patch series.
Their files match the frozen reviewed patches exactly. Permanent LZF threaded
read coverage should be coordinated with the existing thread-pool API.

## Reproduction packets

| Packet | Evidence and replay instructions |
|---|---|
| [Native and correctness](native-and-correctness/README.md) | Same-binary native control, exact Python reads, compiled test receipt, HDF5 1.14.5 compatibility, and source review. |
| [Real ESRF data](esrf-real-data/RESULTS.md) | Ten balanced paired reads of an established diffraction workload, raw records, hashes, and [replay commands](esrf-real-data/REPRODUCE.txt). |

The synthetic complete-read control measured a 3.90x ratio of medians. The
real-data read benchmark measured a 4.34x median paired ratio (4.23x ratio of
marginal medians). Their timers differ; each packet defines its own metric.
Every measured output was checked exactly.

Both are warm-cache measurements on one Linux host per experiment. The real
observations were re-encoded with the existing ESRF benchmark's LZF settings;
the distributed source uses Bitshuffle. The result is not a comparison with
that original codec or a general throughput guarantee. Data and third-party
binaries are obtained from their publishers and are not redistributed here.

The [independent technical review](independent-technical-review.md) and
[root arithmetic check](root-real-data-review.json) describe what was inspected
and what was not rerun. All work was performed by an autonomous AI experiment;
no human peer review, maintainer acceptance, or external adoption is claimed.
Statements about pre-publication status in the frozen packets describe their
capture time. Original licenses and payload manifests are preserved.

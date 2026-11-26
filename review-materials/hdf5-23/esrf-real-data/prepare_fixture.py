#!/usr/bin/env python3
"""Prepare the published ESRF HUG2023 LZF workload from its original data.

Use the acquisition environment containing hdf5plugin to read the distributed
Bitshuffle-compressed source. The benchmark environment needs only native LZF.
The output preserves every tenth source frame, with one full frame per chunk,
no shuffle and no extra checksum filter, as in the cited upstream benchmark.
"""
import argparse
import hashlib
import json
from pathlib import Path

import h5py
import hdf5plugin  # noqa: F401 - registers the source's Bitshuffle filter
import numpy as np

SOURCE_URL = "https://www.silx.org/pub/pyFAI/pyFAI_UM_2020/data_ID13/kevlar.h5"
SOURCE_SHA256 = "1bfdaf688ea82cc42be8886d9d3820827e483efa88f1a050cb40195440ae293a"
BENCHMARK_URL = "https://github.com/silx-kit/hdf5plugin/blob/00a289d333d1f3f48f37ea3fc2bda4cc9c193d0c/doc/hdf5plugin_EuropeanHUG2023/benchmark.py"


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    source_path = args.data_dir / "kevlar.original.h5"
    fixture_path = args.data_dir / "kevlar_hug2023_lzf.h5"
    reference_path = args.data_dir / "kevlar_every_tenth.npy"
    checksum = file_hash(source_path)
    if checksum != SOURCE_SHA256:
        raise RuntimeError(f"Original source SHA-256 changed: {checksum}")
    with h5py.File(source_path, "r") as original:
        source = original["/entry/data/data"]
        indices = list(range(0, source.shape[0], 10))
        shape = (len(indices), *source.shape[1:])
        chunks = (1, *source.shape[1:])
        reference = np.lib.format.open_memmap(reference_path, mode="w+",
                                               shape=shape, dtype=source.dtype)
        digest = hashlib.sha256()
        with h5py.File(fixture_path, "w") as output:
            target = output.create_dataset("data", shape=shape, dtype=source.dtype,
                                           chunks=chunks, compression="lzf")
            for dest_index, source_index in enumerate(indices):
                frame = source[source_index]
                reference[dest_index] = frame
                target[dest_index] = frame
                digest.update(frame.tobytes(order="C"))
                if dest_index % 20 == 0:
                    print(json.dumps({"prepared_frames": dest_index + 1,
                                      "total_frames": len(indices)}), flush=True)
            output.flush()
            storage_size = target.id.get_storage_size()
            masks = [target.id.get_chunk_info(i).filter_mask
                     for i in range(target.id.get_num_chunks())]
            metadata = {
                "source_url": SOURCE_URL,
                "source_sha256": checksum,
                "source_file_bytes": source_path.stat().st_size,
                "source_dataset": source.name,
                "source_shape": list(source.shape),
                "source_dtype": source.dtype.str,
                "source_chunks": list(source.chunks),
                "source_filter_pipeline": repr(source._filters),
                "source_is_lzf": source.compression == "lzf",
                "upstream_workload": BENCHMARK_URL,
                "selection": "[::10]",
                "source_frame_indices": indices,
                "fixture_file": fixture_path.name,
                "fixture_dataset": "data",
                "fixture_shape": list(shape),
                "fixture_dtype": source.dtype.str,
                "fixture_chunks": list(chunks),
                "fixture_compression": target.compression,
                "fixture_shuffle": target.shuffle,
                "fixture_fletcher32": target.fletcher32,
                "fixture_filter_pipeline": repr(target._filters),
                "fixture_chunk_filter_masks": masks,
                "fixture_storage_bytes": storage_size,
                "raw_data_bytes": reference.nbytes,
                "raw_data_sha256": digest.hexdigest(),
                "reference_file": reference_path.name,
                "generation_h5py": h5py.__version__,
                "generation_hdf5": h5py.version.hdf5_version,
                "generation_numpy": np.__version__,
                "provenance_note": "Real diffraction observations re-encoded with the published benchmark's LZF settings; source was distributed with Bitshuffle, not LZF.",
                "redistribution_note": "Original measurement data are not included in the review packet; obtain them from the cited publisher.",
            }
        reference.flush()
    metadata["fixture_file_sha256"] = file_hash(fixture_path)
    metadata["reference_file_sha256"] = file_hash(reference_path)
    (args.data_dir / "fixture_provenance.json").write_text(
        json.dumps(metadata, indent=2) + "\n")
    print(json.dumps({key: value for key, value in metadata.items()
                      if key not in ("source_frame_indices", "fixture_chunk_filter_masks")},
                     indent=2), flush=True)


if __name__ == "__main__":
    main()

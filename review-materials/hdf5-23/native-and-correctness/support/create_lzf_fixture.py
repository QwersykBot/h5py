"""Encode the existing raw fixture using published h5py's bundled LZF."""

from pathlib import Path
import json
import time

import h5py
import numpy as np

metadata = json.loads(Path("fixture-512mib.json").read_text())
array = np.memmap("fixture-512mib.u16", dtype=metadata["dtype"],
                  shape=tuple(metadata["shape"]), mode="r")
started = time.perf_counter()
with h5py.File("fixture-lzf-512mib.h5.tmp", "w") as f:
    dataset = f.create_dataset("data", shape=array.shape, dtype=array.dtype,
                               chunks=tuple(metadata["chunks"]), shuffle=True,
                               compression="lzf")
    for frame in range(array.shape[0]):
        dataset[frame] = array[frame]
    f.flush()
    compressed = dataset.id.get_storage_size()
Path("fixture-lzf-512mib.h5.tmp").rename("fixture-lzf-512mib.h5")
metadata.update(
    filter_pipeline=["shuffle", "lzf"],
    compressed_dataset_bytes=compressed,
    hdf5_file_bytes=Path("fixture-lzf-512mib.h5").stat().st_size,
    generation_seconds=time.perf_counter() - started,
)
Path("fixture-lzf-512mib.json").write_text(json.dumps(metadata, indent=2) + "\n")
print(json.dumps(metadata))

"""Create one deterministic 512 MiB detector-shaped integer fixture."""

from pathlib import Path
import hashlib
import json
import time

import h5py
import numpy as np

shape = (256, 1024, 1024)
chunks = (1, 1024, 1024)
dtype = np.dtype("<u2")
started = time.perf_counter()
digest = hashlib.sha256()
background = (
    np.uint16(1000)
    + (np.arange(1024, dtype=np.uint16)[:, None] // 8) * 4
    + (np.arange(1024, dtype=np.uint16)[None, :] // 16)
)
with h5py.File("fixture-512mib.h5.tmp", "w") as f, open("fixture-512mib.u16.tmp", "wb") as raw:
    ds = f.create_dataset("data", shape=shape, dtype=dtype, chunks=chunks,
                          shuffle=True, compression="gzip", compression_opts=4)
    for frame in range(shape[0]):
        x = np.arange(shape[1] * shape[2], dtype=np.uint32) + np.uint32(frame * shape[1] * shape[2])
        x ^= np.uint32(0x12345678)
        x ^= x >> 16
        x *= np.uint32(0x7FEB352D)
        x ^= x >> 15
        x *= np.uint32(0x846CA68B)
        x ^= x >> 16
        image = background + (x.reshape(shape[1:]) & 31).astype(dtype) + np.uint16(frame % 37)
        image = np.ascontiguousarray(image, dtype=dtype)
        ds[frame] = image
        view = memoryview(image).cast("B")
        raw.write(view)
        digest.update(view)
    f.flush()
    compressed_dataset_bytes = ds.id.get_storage_size()
Path("fixture-512mib.h5.tmp").rename("fixture-512mib.h5")
Path("fixture-512mib.u16.tmp").rename("fixture-512mib.u16")
metadata = {
    "description": "Synthetic detector-shaped smooth background plus deterministic 5-bit noise and per-frame offset",
    "shape": shape, "dtype": dtype.str, "chunks": chunks,
    "logical_bytes": int(np.prod(shape)) * dtype.itemsize,
    "filter_pipeline": ["shuffle", "deflate level 4"],
    "compressed_dataset_bytes": compressed_dataset_bytes,
    "hdf5_file_bytes": Path("fixture-512mib.h5").stat().st_size,
    "reference_sha256": digest.hexdigest(),
    "creator_h5py": h5py.__version__,
    "creator_hdf5": h5py.version.hdf5_version,
    "generation_seconds": time.perf_counter() - started,
}
Path("fixture-512mib.json").write_text(json.dumps(metadata, indent=2) + "\n")
print(json.dumps(metadata))

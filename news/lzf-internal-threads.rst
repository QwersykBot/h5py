New features
------------

* The bundled LZF filter now advertises the capabilities required for concurrent
  filtering with HDF5 2.3.0 or later. LZF-compressed chunks can be decompressed
  concurrently when HDF5's internal thread pool is enabled.

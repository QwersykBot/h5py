New features
------------

* Added ``h5py.set_internal_threads()``, which enables and sizes a thread pool
  that HDF5 uses to apply eligible filters to multiple chunks concurrently.
  It requires HDF5 2.3.0 or later built with a threading package. At least two
  threads are needed; passing ``0`` or ``1`` disables the pool. Disk reads and
  copying data into the output array remain serialized in HDF5 2.3.0. See
  :ref:`internal_threads` for filter requirements and other limitations.

Exposing HDF5 functions
-----------------------

* ``H5TSset_internal_threads``, ``H5Pset_io_threads`` and ``H5Pget_io_threads``
  (requires HDF5 2.3.0 or later).

Building h5py
-------------

* Set ``H5PY_INTERNAL_THREADS`` to ``1`` or ``0`` to override automatic detection
  and build h5py with or without support for HDF5's internal thread pool.

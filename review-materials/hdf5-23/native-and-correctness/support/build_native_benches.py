"""Build the C reader against an existing HDF5 2.3 prefix and two h5py trees."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("--hdf5-prefix", type=Path, required=True)
parser.add_argument("--legacy-root", type=Path, required=True)
parser.add_argument("--class3-root", type=Path, required=True)
parser.add_argument("--cc", default="gcc")
args = parser.parse_args()
prefix = args.hdf5_prefix.resolve()
legacy = args.legacy_root.resolve()
patched = args.class3_root.resolve()
libdir = prefix / "lib64" if (prefix / "lib64").is_dir() else prefix / "lib"
common = [args.cc, "-O2", "-std=c11", "-Wall", "-Wextra", "-I", str(prefix / "include")]
link = ["-L", str(libdir), "-Wl,-rpath," + str(libdir), "-lhdf5"]
commands = []
command = common + ["native_read_bench.c"] + link + ["-o", "native_read_bench"]
subprocess.run(command, check=True)
commands.append(command)
sources = [legacy / "lzf/lzf_filter.c", patched / "lzf/lzf_filter.c",
           legacy / "lzf/lzf/lzf_c.c", legacy / "lzf/lzf/lzf_d.c"]
for variant, filter_source in [("legacy", sources[0]), ("class3", sources[1])]:
    command = common + ["-DREGISTER_LOCAL_LZF", "-I", str(legacy / "lzf"),
                        "-I", str(legacy / "lzf/lzf"), "native_read_bench.c",
                        str(filter_source), str(sources[2]), str(sources[3])]
    command += link + ["-o", "native_lzf_" + variant]
    subprocess.run(command, check=True)
    commands.append(command)
record = {
    "commands": commands,
    "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
    "executables_sha256": {p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                           for p in ["native_read_bench", "native_lzf_legacy", "native_lzf_class3"]},
}
Path("native-build-provenance.json").write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps(record, indent=2))

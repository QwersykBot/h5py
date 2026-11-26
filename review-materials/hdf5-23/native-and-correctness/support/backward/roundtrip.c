#include <hdf5.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lzf_filter.h"

#ifdef H5Z_CLASS_T_VERS_3
#error "This check must compile against genuine pre-2.3 HDF5 headers"
#endif

extern const void *H5PLget_plugin_info(void);

#define CHECK(call) do { if ((call) < 0) { \
    fprintf(stderr, "HDF5 failure: %s\n", #call); return 2; \
} } while (0)

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    unsigned major, minor, release;
    CHECK(H5get_libversion(&major, &minor, &release));
    if (major != H5_VERS_MAJOR || minor != H5_VERS_MINOR || release != H5_VERS_RELEASE)
        return 3;

    const H5Z_class2_t *descriptor = H5PLget_plugin_info();
    if (descriptor->version != H5Z_CLASS_T_VERS) return 4;
    CHECK(register_lzf());
    unsigned filter_config = 0;
    CHECK(H5Zget_filter_info(H5PY_FILTER_LZF, &filter_config));
    if (!(filter_config & H5Z_FILTER_CONFIG_ENCODE_ENABLED) ||
        !(filter_config & H5Z_FILTER_CONFIG_DECODE_ENABLED)) return 5;

    enum { N = 8192 };
    uint16_t input[N], output[N];
    for (unsigned i = 0; i < N; i++) input[i] = (uint16_t)((i / 32) % 16);
    memset(output, 0, sizeof(output));

    hid_t file = H5Fcreate(argv[1], H5F_ACC_TRUNC, H5P_DEFAULT, H5P_DEFAULT);
    CHECK(file);
    const hsize_t dims[1] = {N}, chunks[1] = {256};
    hid_t space = H5Screate_simple(1, dims, NULL);
    CHECK(space);
    hid_t dcpl = H5Pcreate(H5P_DATASET_CREATE);
    CHECK(dcpl);
    CHECK(H5Pset_chunk(dcpl, 1, chunks));
    CHECK(H5Pset_filter(dcpl, H5PY_FILTER_LZF, H5Z_FLAG_OPTIONAL, 0, NULL));
    hid_t dataset = H5Dcreate2(file, "data", H5T_NATIVE_UINT16, space,
                              H5P_DEFAULT, dcpl, H5P_DEFAULT);
    CHECK(dataset);
    CHECK(H5Dwrite(dataset, H5T_NATIVE_UINT16, H5S_ALL, H5S_ALL, H5P_DEFAULT, input));
    CHECK(H5Fflush(file, H5F_SCOPE_LOCAL));
    hsize_t stored_bytes = H5Dget_storage_size(dataset);
    if (stored_bytes == 0 || stored_bytes >= sizeof(input)) return 6;
    CHECK(H5Dclose(dataset));
    CHECK(H5Pclose(dcpl));
    CHECK(H5Sclose(space));
    CHECK(H5Fclose(file));

    file = H5Fopen(argv[1], H5F_ACC_RDONLY, H5P_DEFAULT);
    CHECK(file);
    dataset = H5Dopen2(file, "data", H5P_DEFAULT);
    CHECK(dataset);
    CHECK(H5Dread(dataset, H5T_NATIVE_UINT16, H5S_ALL, H5S_ALL, H5P_DEFAULT, output));
    int equal = memcmp(input, output, sizeof(input)) == 0;
    CHECK(H5Dclose(dataset));
    CHECK(H5Fclose(file));
    CHECK(H5close());
    printf("{\"header_version\":\"%d.%d.%d\",\"runtime_version\":\"%u.%u.%u\","
           "\"descriptor_version\":%d,\"uncompressed_bytes\":%zu,\"stored_bytes\":%llu,"
           "\"exact_equal\":%s}\n", H5_VERS_MAJOR, H5_VERS_MINOR, H5_VERS_RELEASE,
           major, minor, release, descriptor->version, sizeof(input),
           (unsigned long long)stored_bytes, equal ? "true" : "false");
    return equal ? 0 : 1;
}

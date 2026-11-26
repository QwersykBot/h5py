#define _POSIX_C_SOURCE 200809L
#include <hdf5.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>

#ifndef H5_HAVE_THREADS
#error "This benchmark needs an HDF5 build with H5_HAVE_THREADS"
#endif

#ifdef REGISTER_LOCAL_LZF
#include "lzf_filter.h"
#endif

#define CHECK(call) do { if ((call) < 0) { fprintf(stderr, "HDF5 call failed: %s\n", #call); return 2; } } while (0)

static double seconds(clockid_t kind) {
    struct timespec ts;
    if (clock_gettime(kind, &ts) != 0) abort();
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;
}

static long max_rss_kib(void) {
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage) != 0) abort();
    return usage.ru_maxrss;
}

static unsigned process_threads(void) {
    FILE *f = fopen("/proc/self/status", "r");
    if (!f) return 0;
    char line[256];
    unsigned count = 0;
    while (fgets(line, sizeof line, f)) {
        if (sscanf(line, "Threads: %u", &count) == 1) break;
    }
    fclose(f);
    return count;
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: native_read_bench FILE.h5 REFERENCE.u16 THREADS IO_ENABLED\n");
        return 2;
    }
    unsigned threads = (unsigned)strtoul(argv[3], NULL, 10);
    bool enabled = strtoul(argv[4], NULL, 10) != 0;
    unsigned major, minor, release;
    bool observed_enabled = false;
    double total_start = seconds(CLOCK_MONOTONIC);
    CHECK(H5open());
    CHECK(H5get_libversion(&major, &minor, &release));
    if (major != 2 || minor != 3 || release != 0) {
        fprintf(stderr, "Expected HDF5 2.3.0, found %u.%u.%u\n", major, minor, release);
        return 2;
    }
#ifdef REGISTER_LOCAL_LZF
    CHECK(register_lzf());
#endif
    CHECK(H5TSset_internal_threads(threads));
    unsigned observed_threads = process_threads();
    hid_t fapl = H5Pcreate(H5P_FILE_ACCESS);
    CHECK(fapl);
    CHECK(H5Pset_fapl_sec2(fapl));
    hid_t file = H5Fopen(argv[1], H5F_ACC_RDONLY, fapl);
    CHECK(file);
    hid_t dapl = H5Pcreate(H5P_DATASET_ACCESS);
    CHECK(dapl);
    /* Every fixture chunk is 2 MiB, so this 1 MiB cache cannot retain one. */
    CHECK(H5Pset_chunk_cache(dapl, 521, 1024 * 1024, 0.75));
    hid_t dataset = H5Dopen2(file, "/data", dapl);
    CHECK(dataset);
    hid_t space = H5Dget_space(dataset);
    CHECK(space);
    hssize_t elements = H5Sget_simple_extent_npoints(space);
    if (elements <= 0 || (uint64_t)elements > SIZE_MAX / sizeof(uint16_t)) return 2;
    size_t bytes = (size_t)elements * sizeof(uint16_t);
    uint16_t *data = malloc(bytes);
    if (!data) { perror("malloc output"); return 2; }
    hid_t dxpl = H5Pcreate(H5P_DATASET_XFER);
    CHECK(dxpl);
    CHECK(H5Pset_selection_io(dxpl, H5D_SELECTION_IO_MODE_OFF));
    CHECK(H5Pset_io_threads(dxpl, enabled));
    CHECK(H5Pget_io_threads(dxpl, &observed_enabled));
    if (observed_enabled != enabled) return 2;
    double read_start = seconds(CLOCK_MONOTONIC);
    double cpu_start = seconds(CLOCK_PROCESS_CPUTIME_ID);
    CHECK(H5Dread(dataset, H5T_NATIVE_UINT16, H5S_ALL, H5S_ALL, dxpl, data));
    double cpu_seconds = seconds(CLOCK_PROCESS_CPUTIME_ID) - cpu_start;
    double read_seconds = seconds(CLOCK_MONOTONIC) - read_start;
    CHECK(H5Pclose(dxpl));
    CHECK(H5Sclose(space));
    CHECK(H5Dclose(dataset));
    CHECK(H5Pclose(dapl));
    CHECK(H5Fclose(file));
    CHECK(H5Pclose(fapl));
    CHECK(H5TSset_internal_threads(0));
    CHECK(H5close());
    double total_seconds = seconds(CLOCK_MONOTONIC) - total_start;
    long read_rss = max_rss_kib();

    /* Compare every output byte against the separately stored source array. */
    FILE *reference = fopen(argv[2], "rb");
    if (!reference) { perror("reference"); return 2; }
    const size_t block = 8 * 1024 * 1024;
    unsigned char *buffer = malloc(block);
    if (!buffer) return 2;
    size_t offset = 0;
    bool equal = true;
    while (offset < bytes) {
        size_t count = bytes - offset < block ? bytes - offset : block;
        if (fread(buffer, 1, count, reference) != count ||
            memcmp(buffer, (unsigned char *)data + offset, count) != 0) {
            equal = false;
            break;
        }
        offset += count;
    }
    if (equal && fgetc(reference) != EOF) equal = false;
    fclose(reference);
    free(buffer);
    free(data);
    printf("{\"hdf5\":\"%u.%u.%u\",\"requested_threads\":%u,"
           "\"io_threads_enabled\":%s,\"process_threads_after_setup\":%u,"
           "\"bytes\":%zu,\"read_seconds\":%.9f,\"read_cpu_seconds\":%.9f,"
           "\"complete_read_seconds\":%.9f,\"read_peak_rss_kib\":%ld,"
           "\"process_peak_rss_kib\":%ld,\"exact_equal\":%s}\n",
           major, minor, release, threads, enabled ? "true" : "false", observed_threads,
           bytes, read_seconds, cpu_seconds, total_seconds, read_rss,
           max_rss_kib(), equal ? "true" : "false");
    return equal ? 0 : 1;
}

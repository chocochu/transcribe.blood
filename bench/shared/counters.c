// Process accounting only. This is not a whole-system or GPU power monitor.
#include <libproc.h>
#include <stdint.h>
#include <sys/resource.h>
#include <unistd.h>

uint64_t process_energy_nj(void) {
    struct rusage_info_v6 usage;
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *) &usage) != 0) {
        return 0;
    }
    return usage.ri_energy_nj;
}

# Linux memory API experiment

This is a real Linux kernel behavior experiment for a small C wrapper, not a
new kernel, MiniLinux qualification, or a claim that an entire OS is correct.
The existing MiniLinux repository, QEMU, and images are not modified or run.

`candidate.c` deliberately uses a shared mapping for a private-page promise and
retains write permission when read-only protection was requested.
`src/testlab/operating_system_probe.c` is the sole canonical, packaged observer:
it owns the actual memory accesses, fork, pipe markers, waitpid,
parent memory readback, core-dump suppression, and child cleanup. Candidate
code supplies two C operations and never supplies a verdict. The observer is
compiled with the exact candidate and its executable digest is retained.

The writable case is a positive control. In the fork case a private mapping
must leave the parent's byte at 17 while the child writes 99. In the read-only
case reading must still work; the child's actual attempted write must terminate
with SIGSEGV, as observed by the probe's waitpid, after a pre-write pipe marker.
These meanings follow the Linux man-pages for
[mmap](https://man7.org/linux/man-pages/man2/mmap.2.html),
[mprotect](https://man7.org/linux/man-pages/man2/mprotect.2.html), and
[waitpid](https://man7.org/linux/man-pages/man2/waitpid.2.html).

Only Linux with GCC executes this experiment. Native Windows or a missing GCC
produces incomplete evidence with invalid domain facts, so the host must report
PENDING. A real WSL Linux invocation is a separate Linux environment and can run
the experiment. The observer does not automatically switch environments.

The local environment probe found WSL Ubuntu 24.04, Linux
6.6.114.1-microsoft-standard-WSL2, GCC 13.3.0, and Python 3.12.3. These are
discovery facts, not experiment results. Each actual run records its own
kernel, compiler identity, commands, raw stdout/stderr, exit status, binary
hash, measurements, and timeout/cleanup information.

Trusted boundary: host, Python observer, C probe, compiler/runtime, and kernel.
This is not containment for a hostile C program with the same OS permissions.
The probe reaps its forked child on normal completion and handled termination;
the outer observer owns a separate process group and terminates it on timeout
or cancellation. Forced OS termination or a compromised compiler are not
claimed to be solved by these records.

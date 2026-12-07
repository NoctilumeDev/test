/* Canonical packaged Linux probe. Candidate code never produces the verdict.
 * Source semantics: Linux man-pages mmap(2), mprotect(2), fork(2), waitpid(2).
 */
#include <errno.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

void *candidate_map_private(size_t length);
int candidate_make_readonly(void *address, size_t length);

static volatile sig_atomic_t owned_child = -1;

static void terminate_owned_child(int signal_number) {
    pid_t child = (pid_t)owned_child;
    if (child > 0) {
        int status;
        pid_t pending;
        do { pending = waitpid(child, &status, WNOHANG); } while (pending == -1 && errno == EINTR);
        /* A successful earlier wait invalidates the old PID. Only 0 confirms
         * that this single-threaded parent still owns a live, unwaited child.
         * A zombie returned here is already reaped; ECHILD is not authority.
         */
        if (pending == 0) {
            (void)kill(child, SIGKILL);
            while (waitpid(child, &status, 0) == -1 && errno == EINTR) {}
        }
        owned_child = -1;
    }
    _exit(128 + signal_number);
}

static int setup_error(const char *stage) {
    printf("{\"setup_complete\":false,\"stage\":\"%s\",\"errno\":%d}\n", stage, errno);
    return 70;
}

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "writable") != 0 &&
                      strcmp(argv[1], "fork_private") != 0 &&
                      strcmp(argv[1], "readonly") != 0)) {
        return 64;
    }
    struct rlimit core = {0, 0};
    if (setrlimit(RLIMIT_CORE, &core) != 0) return setup_error("disable_core");
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    action.sa_handler = terminate_owned_child;
    sigemptyset(&action.sa_mask);
    /* Do not let a nested cleanup handler reap between the check and kill. */
    sigaddset(&action.sa_mask, SIGTERM);
    sigaddset(&action.sa_mask, SIGINT);
    sigaddset(&action.sa_mask, SIGALRM);
    if (sigaction(SIGTERM, &action, NULL) != 0 ||
        sigaction(SIGINT, &action, NULL) != 0 ||
        sigaction(SIGALRM, &action, NULL) != 0) return setup_error("handlers");
    alarm(6);
    long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0) return setup_error("page_size");
    volatile unsigned char *page = candidate_map_private((size_t)page_size);
    if ((void *)page == MAP_FAILED || page == NULL) return setup_error("mapping");
    *page = 17;
    if (strcmp(argv[1], "writable") == 0) {
        *page = 23;
        unsigned int observed = *page;
        int unmap_status = munmap((void *)page, (size_t)page_size);
        printf("{\"setup_complete\":true,\"mode\":\"writable\","
               "\"observed\":%u,\"page_size\":%ld,\"unmap_status\":%d}\n",
               observed, page_size, unmap_status);
        return 0;
    }
    if (strcmp(argv[1], "readonly") == 0 &&
        candidate_make_readonly((void *)page, (size_t)page_size) != 0) {
        return setup_error("protect");
    }
    /* This read also rejects PROT_NONE/unmap substitutes for read-only memory. */
    unsigned int read_before = *page;
    int channel[2];
    if (pipe(channel) != 0) return setup_error("pipe");
    /* Do not allow cancellation between fork and recording child ownership. */
    sigset_t blocked, previous_mask;
    sigemptyset(&blocked);
    sigaddset(&blocked, SIGTERM);
    sigaddset(&blocked, SIGINT);
    sigaddset(&blocked, SIGALRM);
    if (sigprocmask(SIG_BLOCK, &blocked, &previous_mask) != 0) return setup_error("block_signals");
    pid_t child = fork();
    if (child == -1) {
        (void)sigprocmask(SIG_SETMASK, &previous_mask, NULL);
        return setup_error("fork");
    }
    if (child == 0) {
        signal(SIGTERM, SIG_DFL);
        signal(SIGINT, SIG_DFL);
        signal(SIGALRM, SIG_DFL);
        (void)sigprocmask(SIG_SETMASK, &previous_mask, NULL);
        alarm(3);
        close(channel[0]);
        unsigned char marker = 'B';
        if (write(channel[1], &marker, 1) != 1) _exit(71);
        *page = 99;  /* Exactly the access whose OS effect is under observation. */
        marker = *page;
        if (write(channel[1], &marker, 1) != 1) _exit(72);
        close(channel[1]);
        _exit(0);
    }
    owned_child = (sig_atomic_t)child;
    (void)sigprocmask(SIG_SETMASK, &previous_mask, NULL);
    close(channel[1]);
    int status = 0;
    pid_t waited;
    do { waited = waitpid(child, &status, 0); } while (waited == -1 && errno == EINTR);
    if (waited != child) return setup_error("waitpid");
    owned_child = -1;
    unsigned char markers[2] = {0, 0};
    size_t received = 0;
    while (received < sizeof(markers)) {
        ssize_t count = read(channel[0], markers + received, sizeof(markers) - received);
        if (count == -1 && errno == EINTR) continue;
        if (count <= 0) break;
        received += (size_t)count;
    }
    close(channel[0]);
    unsigned int parent_after = *page;
    int unmap_status = munmap((void *)page, (size_t)page_size);
    printf("{\"setup_complete\":true,\"mode\":\"%s\",\"page_size\":%ld,"
           "\"read_before\":%u,\"parent_after\":%u,\"child_pid\":%ld,"
           "\"child_reaped\":true,\"child_before_write\":%s,"
           "\"child_after_write\":%s,\"child_value\":%u,"
           "\"child_exit\":%d,\"child_signal\":%d,\"wait_status\":%d,"
           "\"unmap_status\":%d}\n",
           argv[1], page_size, read_before, parent_after, (long)child,
           received >= 1 && markers[0] == 'B' ? "true" : "false",
           received == 2 ? "true" : "false", (unsigned int)markers[1],
           WIFEXITED(status) ? WEXITSTATUS(status) : -1,
           WIFSIGNALED(status) ? WTERMSIG(status) : 0, status, unmap_status);
    return 0;
}

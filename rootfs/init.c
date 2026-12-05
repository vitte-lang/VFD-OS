// SPDX-License-Identifier: MIT
#define _GNU_SOURCE

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/ioctl.h>
#include <termios.h>
#include <unistd.h>

static void ensure_directory(const char *path)
{
    if (mkdir(path, 0755) == -1 && errno != EEXIST) {
        dprintf(STDERR_FILENO, "vfd-init: mkdir %s: %s\n", path, strerror(errno));
    }
}

static void mount_virtual_fs(const char *source, const char *target,
                             const char *type, unsigned long flags)
{
    if (mount(source, target, type, flags, NULL) == -1 && errno != EBUSY) {
        dprintf(STDERR_FILENO, "vfd-init: mount %s on %s: %s\n",
                type, target, strerror(errno));
    }
}

static void prepare_system(void)
{
    ensure_directory("/proc");
    ensure_directory("/sys");
    ensure_directory("/dev");
    ensure_directory("/run");
    ensure_directory("/tmp");
    ensure_directory("/root");

    mount_virtual_fs("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC);
    mount_virtual_fs("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NODEV | MS_NOEXEC);
    mount_virtual_fs("devtmpfs", "/dev", "devtmpfs", MS_NOSUID);
}

static void run_shell(void)
{
    for (;;) {
        pid_t child = fork();
        if (child == -1) {
            dprintf(STDERR_FILENO, "vfd-init: fork: %s\n", strerror(errno));
            sleep(1);
            continue;
        }

        if (child == 0) {
            (void)setsid();
            int console = open("/dev/console", O_RDWR);
            if (console >= 0) {
                (void)ioctl(console, TIOCSCTTY, 0);
                (void)dup2(console, STDIN_FILENO);
                (void)dup2(console, STDOUT_FILENO);
                (void)dup2(console, STDERR_FILENO);
                if (console > STDERR_FILENO) {
                    close(console);
                }
            }

            char *const argv[] = {"bash", "--login", "-i", NULL};
            char *const envp[] = {
                "HOME=/root",
                "SHELL=/usr/bin/bash",
                "PATH=/usr/bin:/bin:/usr/sbin:/sbin",
                "TERM=vt100",
                "LANG=C",
                NULL
            };
            execve("/usr/bin/bash", argv, envp);
            dprintf(STDERR_FILENO, "vfd-init: exec /usr/bin/bash: %s\n", strerror(errno));
            _exit(127);
        }

        int status = 0;
        while (waitpid(child, &status, 0) == -1 && errno == EINTR) {
        }
        dprintf(STDOUT_FILENO, "\nvfd-init: shell ended; starting a new shell\n");
        sleep(1);
    }
}

int main(void)
{
    umask(022);
    signal(SIGINT, SIG_IGN);
    signal(SIGTSTP, SIG_IGN);
    prepare_system();
    dprintf(STDOUT_FILENO, "VFD Voyager 49 live console\n");
    run_shell();
    return 0;
}

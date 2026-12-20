#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#define MAX_TASKS 4096
#define MAX_WORKERS 16
#define LINE_BUF 4096

struct task {
    char kind;
    char *puzzle;
    char *spec;
};

struct slot {
    pid_t pid;
    size_t task_index;
};

static char *dup_str(const char *s) {
    size_t n = strlen(s) + 1;
    char *copy = malloc(n);
    if (!copy) {
        perror("malloc");
        exit(3);
    }
    memcpy(copy, s, n);
    return copy;
}

static size_t read_tasks(struct task *tasks) {
    char buf[LINE_BUF];
    size_t count = 0;
    while (fgets(buf, sizeof(buf), stdin)) {
        size_t len = strlen(buf);
        if (len == sizeof(buf) - 1 && buf[len - 1] != '\n') {
            fprintf(stderr, "probe_runner: input line too long\n");
            exit(3);
        }
        while (len > 0 && (buf[len - 1] == '\n' || buf[len - 1] == '\r')) {
            buf[--len] = '\0';
        }
        if (len == 0) {
            continue;
        }
        if (count >= MAX_TASKS) {
            fprintf(stderr, "probe_runner: too many tasks\n");
            exit(3);
        }
        char *tab1 = strchr(buf, '\t');
        if (!tab1 || tab1 != buf + 1 || (buf[0] != 'B' && buf[0] != 'L')) {
            fprintf(stderr, "probe_runner: malformed task line\n");
            exit(3);
        }
        char *puzzle = tab1 + 1;
        char *spec = NULL;
        if (buf[0] == 'L') {
            char *tab2 = strchr(puzzle, '\t');
            if (!tab2 || tab2 == puzzle || tab2[1] == '\0' || strchr(tab2 + 1, '\t')) {
                fprintf(stderr, "probe_runner: malformed spec line\n");
                exit(3);
            }
            *tab2 = '\0';
            spec = tab2 + 1;
        } else if (*puzzle == '\0' || strchr(puzzle, '\t')) {
            fprintf(stderr, "probe_runner: malformed puzzle line\n");
            exit(3);
        }
        tasks[count].kind = buf[0];
        tasks[count].puzzle = dup_str(puzzle);
        tasks[count].spec = spec ? dup_str(spec) : NULL;
        count++;
    }
    if (ferror(stdin)) {
        perror("stdin");
        exit(3);
    }
    return count;
}

static pid_t spawn_task(const char *sim, const char *save, const struct task *t, int devnull) {
    pid_t pid = fork();
    if (pid < 0) {
        perror("fork");
        return -1;
    }
    if (pid == 0) {
        if (dup2(devnull, STDIN_FILENO) < 0 ||
            dup2(devnull, STDOUT_FILENO) < 0 ||
            dup2(devnull, STDERR_FILENO) < 0) {
            _exit(126);
        }
        if (devnull > STDERR_FILENO) {
            close(devnull);
        }
        char *argv[16];
        int i = 0;
        argv[i++] = (char *)sim;
        if (t->kind == 'L') {
            argv[i++] = "-L";
            argv[i++] = t->spec;
        } else {
            argv[i++] = "-l";
            argv[i++] = t->puzzle;
        }
        argv[i++] = "-j";
        argv[i++] = "1";
        argv[i++] = "--info";
        argv[i++] = "-S";
        argv[i++] = "--limit";
        argv[i++] = "150000";
        argv[i++] = "--total-limit";
        argv[i++] = "1000000000";
        argv[i++] = "-r";
        argv[i++] = "0";
        argv[i++] = (char *)save;
        argv[i] = NULL;
        execv(sim, argv);
        _exit(127);
    }
    return pid;
}

static void terminate_active(struct slot *active, long workers) {
    for (long s = 0; s < workers; s++) {
        if (active[s].pid > 0) {
            kill(active[s].pid, SIGTERM);
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: %s <workers> <sim> <save>\n", argv[0]);
        return 3;
    }
    char *end = NULL;
    long workers = strtol(argv[1], &end, 10);
    if (!end || *end != '\0' || workers < 1 || workers > MAX_WORKERS) {
        fprintf(stderr, "probe_runner: invalid worker count\n");
        return 3;
    }
    const char *sim = argv[2];
    const char *save = argv[3];

    static struct task tasks[MAX_TASKS];
    size_t total = read_tasks(tasks);
    int devnull = open("/dev/null", O_RDWR);
    if (devnull < 0) {
        perror("/dev/null");
        return 3;
    }

    struct slot active[MAX_WORKERS];
    memset(active, 0, sizeof(active));
    size_t next = 0;
    size_t running = 0;
    int had_error = 0;

    while ((!had_error && next < total) || running > 0) {
        while (!had_error && next < total && running < (size_t)workers) {
            for (long s = 0; s < workers; s++) {
                if (active[s].pid == 0) {
                    pid_t child = spawn_task(sim, save, &tasks[next], devnull);
                    if (child < 0) {
                        had_error = 1;
                        terminate_active(active, workers);
                        break;
                    }
                    active[s].pid = child;
                    active[s].task_index = next;
                    next++;
                    running++;
                    break;
                }
            }
        }
        if (running == 0) {
            break;
        }

        int status = 0;
        pid_t done = waitpid(-1, &status, 0);
        if (done < 0) {
            if (errno == EINTR) {
                continue;
            }
            perror("waitpid");
            had_error = 1;
            break;
        }

        size_t idx = 0;
        int found = 0;
        for (long s = 0; s < workers; s++) {
            if (active[s].pid == done) {
                idx = active[s].task_index;
                active[s].pid = 0;
                running--;
                found = 1;
                break;
            }
        }
        if (!found) {
            continue;
        }

        if (WIFEXITED(status)) {
            int code = WEXITSTATUS(status);
            if (code == 0) {
                printf("OK\t%s\n", tasks[idx].puzzle);
            } else if (code == 1 || code == 2) {
                printf("NO\t%s\n", tasks[idx].puzzle);
            } else {
                printf("ERR\t%s\texit:%d\n", tasks[idx].puzzle, code);
                if (!had_error) {
                    had_error = 1;
                    terminate_active(active, workers);
                }
            }
        } else if (WIFSIGNALED(status)) {
            printf("ERR\t%s\tsig:%d\n", tasks[idx].puzzle, WTERMSIG(status));
            if (!had_error) {
                had_error = 1;
                terminate_active(active, workers);
            }
        } else {
            printf("ERR\t%s\tstatus:%d\n", tasks[idx].puzzle, status);
            if (!had_error) {
                had_error = 1;
                terminate_active(active, workers);
            }
        }
    }

    fflush(stdout);
    close(devnull);
    for (size_t i = 0; i < total; i++) {
        free(tasks[i].puzzle);
        free(tasks[i].spec);
    }
    return had_error ? 1 : 0;
}

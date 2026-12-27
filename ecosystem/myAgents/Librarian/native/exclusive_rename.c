/* Build with the local macOS SDK. Success never replaces an existing name. */
#include <stdio.h>

int librarian_rename_exclusive(int from_fd, const char *from_name,
                               int to_fd, const char *to_name) {
    return renameatx_np(from_fd, from_name, to_fd, to_name, RENAME_EXCL);
}

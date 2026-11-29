#include <unistd.h>
/* libdsdp calls exit(0) on sparse-factorisation / memory failures (sdpnfac.c, sdpsymb.c).  libseasdpi.so is linked with
 * -Wl,--wrap=exit, so every exit() inside it lands here and ends the process with the distinguishable code 70 (and without running
 * atexit handlers of the host process).  The worker host reports exit code 70 as a failed solve. */
void __wrap_exit(int c){ (void) c; _exit(70); }

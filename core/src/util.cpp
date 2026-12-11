#include "util.h"

#include <sys/syscall.h>
#include <unistd.h>

#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>

namespace cb {

namespace {
bool g_quiet = false;
bool g_verbose = false;

void vlog(const char* level, const char* fmt, va_list ap) {
  char msg[512];
  vsnprintf(msg, sizeof msg, fmt, ap);
  time_t now = time(nullptr);
  struct tm tmv;
  localtime_r(&now, &tmv);
  char ts[16];
  strftime(ts, sizeof ts, "%H:%M:%S", &tmv);
  // One fprintf per line keeps lines from different threads from interleaving.
  fprintf(stderr, "%s %-5s [tid %ld] %s\n", ts, level, thread_id(), msg);
}
}  // namespace

void fatal(const char* what, int err) {
  fprintf(stderr, "FATAL: %s failed: %s\n", what, strerror(err));
  std::_Exit(70);
}

long thread_id() { return static_cast<long>(syscall(SYS_gettid)); }

void name_this_thread(const std::string& name) {
  // Linux limits thread names to 15 characters plus the terminator.
  std::string n = name.substr(0, 15);
  int rc = pthread_setname_np(pthread_self(), n.c_str());
  if (rc != 0) log_error("pthread_setname_np: %s", strerror(rc));
}

void set_quiet(bool quiet) { g_quiet = quiet; }
void set_verbose(bool verbose) { g_verbose = verbose; }
bool is_verbose() { return g_verbose; }

void log_info(const char* fmt, ...) {
  if (g_quiet) return;
  va_list ap;
  va_start(ap, fmt);
  vlog("INFO", fmt, ap);
  va_end(ap);
}

void log_error(const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  vlog("ERROR", fmt, ap);
  va_end(ap);
}

}  // namespace cb

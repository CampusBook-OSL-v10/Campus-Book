// util.h - small helpers shared by the whole core: logging, error handling and
// thin RAII wrappers around pthread mutexes and condition variables.
//
// Every pthread_* call returns an error code instead of setting errno. The
// wrappers check that code, so no call site can forget to.
#pragma once

#include <pthread.h>

#include <string>

namespace cb {

// Print a message with the error text for `err` and terminate the process.
// Only used for programming errors (e.g. a mutex that cannot be locked).
[[noreturn]] void fatal(const char* what, int err);

// Logging goes to stderr. Each line carries the Linux thread id (the same
// number `ps -T` shows in the SPID column), which makes the thread pool visible.
void log_info(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
void log_error(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
void set_quiet(bool quiet);
void set_verbose(bool verbose);
bool is_verbose();

// Linux thread id (gettid). Matches the SPID column of `ps -T`.
long thread_id();

// Give the calling thread a name that `ps -T -o spid,comm` will show.
void name_this_thread(const std::string& name);

class Mutex {
 public:
  Mutex() {
    int rc = pthread_mutex_init(&m_, nullptr);
    if (rc != 0) fatal("pthread_mutex_init", rc);
  }
  ~Mutex() { pthread_mutex_destroy(&m_); }
  Mutex(const Mutex&) = delete;
  Mutex& operator=(const Mutex&) = delete;

  void lock() {
    int rc = pthread_mutex_lock(&m_);
    if (rc != 0) fatal("pthread_mutex_lock", rc);
  }
  void unlock() {
    int rc = pthread_mutex_unlock(&m_);
    if (rc != 0) fatal("pthread_mutex_unlock", rc);
  }
  pthread_mutex_t* native() { return &m_; }

 private:
  pthread_mutex_t m_;
};

// Locks in the constructor, unlocks in the destructor (so early returns are safe).
class Guard {
 public:
  explicit Guard(Mutex& m) : m_(m) { m_.lock(); }
  ~Guard() { m_.unlock(); }
  Guard(const Guard&) = delete;
  Guard& operator=(const Guard&) = delete;

 private:
  Mutex& m_;
};

class CondVar {
 public:
  CondVar() {
    int rc = pthread_cond_init(&c_, nullptr);
    if (rc != 0) fatal("pthread_cond_init", rc);
  }
  ~CondVar() { pthread_cond_destroy(&c_); }
  CondVar(const CondVar&) = delete;
  CondVar& operator=(const CondVar&) = delete;

  // Caller must hold `m`. Always call inside a `while (!condition)` loop,
  // because wakeups can be spurious.
  void wait(Mutex& m) {
    int rc = pthread_cond_wait(&c_, m.native());
    if (rc != 0) fatal("pthread_cond_wait", rc);
  }
  void notify_one() {
    int rc = pthread_cond_signal(&c_);
    if (rc != 0) fatal("pthread_cond_signal", rc);
  }
  void notify_all() {
    int rc = pthread_cond_broadcast(&c_);
    if (rc != 0) fatal("pthread_cond_broadcast", rc);
  }

 private:
  pthread_cond_t c_;
};

}  // namespace cb

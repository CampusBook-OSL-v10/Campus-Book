// server.h - the socket layer: accept connections, read lines, send replies.
#pragma once

#include <sys/types.h>

#include <atomic>
#include <csignal>
#include <string>

#include "engine.h"
#include "thread_pool.h"

namespace cb {

// Set from the SIGTERM/SIGINT handler and read by every worker thread.
// It must be std::atomic, not `volatile sig_atomic_t`: sig_atomic_t is only
// guaranteed safe between a handler and the thread it interrupted, while here
// OTHER threads read it too (ThreadSanitizer reported exactly this race).
// A lock-free atomic is also allowed inside a signal handler.
extern std::atomic<int> g_stop;
void install_signal_handlers();

struct ServerConfig {
  std::string socket_path = "/tmp/campusbook.sock";
  int tcp_port = 0;                    // > 0 selects TCP instead of the Unix socket
  std::string bind_addr = "127.0.0.1"; // TCP only
  size_t workers = 4;
  size_t queue_capacity = 1024;
  int idle_timeout_s = 30;             // drop clients that send nothing for this long
  mode_t socket_mode = 0660;
};

class Server {
 public:
  Server(Engine& engine, const ServerConfig& cfg) : engine_(engine), cfg_(cfg) {}
  ~Server();

  bool open_listener();   // socket + bind + listen (false on failure)
  int run();              // accept loop; returns the process exit code

 private:
  bool open_unix();
  bool open_tcp();
  void serve_connection(int fd);

  Engine& engine_;
  ServerConfig cfg_;
  int listen_fd_ = -1;
  bool unlink_on_exit_ = false;
};

}  // namespace cb

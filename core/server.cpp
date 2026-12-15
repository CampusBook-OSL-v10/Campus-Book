#include "server.h"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

#include <cerrno>
#include <cstdio>
#include <cstring>

#include "protocol.h"

namespace cb {

std::atomic<int> g_stop{0};
static_assert(std::atomic<int>::is_always_lock_free, "must be lock-free to use in a signal handler");

static void on_stop_signal(int) { g_stop.store(1); }  // async-signal-safe: one lock-free store

void install_signal_handlers() {
  struct sigaction sa;
  memset(&sa, 0, sizeof sa);
  sa.sa_handler = on_stop_signal;
  sigemptyset(&sa.sa_mask);
  sa.sa_flags = 0;  // no SA_RESTART: blocking calls return EINTR so we notice quickly
  if (sigaction(SIGTERM, &sa, nullptr) != 0) fatal("sigaction(SIGTERM)", errno);
  if (sigaction(SIGINT, &sa, nullptr) != 0) fatal("sigaction(SIGINT)", errno);

  // A client that disconnects mid-reply must not kill the whole daemon.
  struct sigaction ign;
  memset(&ign, 0, sizeof ign);
  ign.sa_handler = SIG_IGN;
  sigemptyset(&ign.sa_mask);
  if (sigaction(SIGPIPE, &ign, nullptr) != 0) fatal("sigaction(SIGPIPE)", errno);
}

Server::~Server() {
  if (listen_fd_ >= 0) close(listen_fd_);
  if (unlink_on_exit_) unlink(cfg_.socket_path.c_str());
}

// ----------------------------------------------------------------- listeners --

bool Server::open_unix() {
  struct sockaddr_un addr;
  memset(&addr, 0, sizeof addr);
  addr.sun_family = AF_UNIX;
  if (cfg_.socket_path.size() >= sizeof addr.sun_path) {
    log_error("socket path too long (max %zu): %s", sizeof addr.sun_path - 1,
              cfg_.socket_path.c_str());
    return false;
  }
  memcpy(addr.sun_path, cfg_.socket_path.c_str(), cfg_.socket_path.size());

  // Deal with a leftover socket file from a previous run.
  struct stat st;
  if (lstat(cfg_.socket_path.c_str(), &st) == 0) {
    if (!S_ISSOCK(st.st_mode)) {
      log_error("%s exists and is not a socket; refusing to delete it", cfg_.socket_path.c_str());
      return false;
    }
    int probe = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (probe >= 0) {
      bool alive = connect(probe, reinterpret_cast<sockaddr*>(&addr), sizeof addr) == 0;
      close(probe);
      if (alive) {
        log_error("another campusbookd is already listening on %s", cfg_.socket_path.c_str());
        return false;
      }
    }
    if (unlink(cfg_.socket_path.c_str()) != 0) {
      log_error("unlink stale socket: %s", strerror(errno));
      return false;
    }
  }

  listen_fd_ = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (listen_fd_ < 0) {
    log_error("socket: %s", strerror(errno));
    return false;
  }
  // Create the file with the right permissions from the start (no window where
  // it is more open than intended).
  mode_t old_umask = umask(~cfg_.socket_mode & 0777);
  int rc = bind(listen_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof addr);
  int bind_errno = errno;
  umask(old_umask);
  if (rc != 0) {
    log_error("bind %s: %s", cfg_.socket_path.c_str(), strerror(bind_errno));
    return false;
  }
  unlink_on_exit_ = true;
  if (listen(listen_fd_, 1024) != 0) {
    log_error("listen: %s", strerror(errno));
    return false;
  }
  log_info("listening on unix socket %s", cfg_.socket_path.c_str());
  return true;
}

bool Server::open_tcp() {
  listen_fd_ = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (listen_fd_ < 0) {
    log_error("socket: %s", strerror(errno));
    return false;
  }
  int one = 1;
  if (setsockopt(listen_fd_, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one) != 0) {
    log_error("setsockopt(SO_REUSEADDR): %s", strerror(errno));
    return false;
  }
  struct sockaddr_in addr;
  memset(&addr, 0, sizeof addr);
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<uint16_t>(cfg_.tcp_port));
  if (inet_pton(AF_INET, cfg_.bind_addr.c_str(), &addr.sin_addr) != 1) {
    log_error("bad --bind address: %s", cfg_.bind_addr.c_str());
    return false;
  }
  if (bind(listen_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof addr) != 0) {
    log_error("bind %s:%d: %s", cfg_.bind_addr.c_str(), cfg_.tcp_port, strerror(errno));
    return false;
  }
  if (listen(listen_fd_, 1024) != 0) {
    log_error("listen: %s", strerror(errno));
    return false;
  }
  log_info("listening on tcp %s:%d", cfg_.bind_addr.c_str(), cfg_.tcp_port);
  return true;
}

bool Server::open_listener() { return cfg_.tcp_port > 0 ? open_tcp() : open_unix(); }

// --------------------------------------------------------------- connections --

namespace {

enum class ReadResult { Line, Eof, Timeout, TooLong, Stopped, Error };

// Send the whole string, even if send() only accepts part of it.
bool send_all(int fd, const std::string& data) {
  size_t sent = 0;
  while (sent < data.size()) {
    ssize_t n = send(fd, data.data() + sent, data.size() - sent, MSG_NOSIGNAL);
    if (n < 0) {
      if (errno == EINTR) continue;
      return false;  // EPIPE, ECONNRESET, or send timeout: the client is gone
    }
    sent += static_cast<size_t>(n);
  }
  return true;
}

// Read one '\n'-terminated line. `buf` keeps bytes that arrived after the newline
// (TCP is a byte stream, so one recv() can contain half a line or three lines).
ReadResult read_line(int fd, std::string* buf, std::string* line, int idle_timeout_s) {
  const int kPollMs = 250;  // wake up regularly to notice shutdown and idleness
  int idle_ms = 0;
  for (;;) {
    size_t pos = buf->find('\n');
    if (pos != std::string::npos) {
      if (pos > kMaxLineLength) return ReadResult::TooLong;
      *line = buf->substr(0, pos);
      buf->erase(0, pos + 1);
      return ReadResult::Line;
    }
    if (buf->size() > kMaxLineLength) return ReadResult::TooLong;
    if (g_stop.load()) return ReadResult::Stopped;
    if (idle_ms >= idle_timeout_s * 1000) return ReadResult::Timeout;

    struct pollfd p;
    p.fd = fd;
    p.events = POLLIN;
    p.revents = 0;
    int rc = poll(&p, 1, kPollMs);
    if (rc < 0) {
      if (errno == EINTR) continue;
      return ReadResult::Error;
    }
    if (rc == 0) {
      idle_ms += kPollMs;
      continue;
    }
    char tmp[512];
    ssize_t n = recv(fd, tmp, sizeof tmp, 0);
    if (n < 0) {
      if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) continue;
      return ReadResult::Error;
    }
    if (n == 0) {  // peer closed
      if (buf->empty()) return ReadResult::Eof;
      *line = *buf;  // last line had no trailing newline: still process it
      buf->clear();
      return ReadResult::Line;
    }
    buf->append(tmp, static_cast<size_t>(n));
    idle_ms = 0;
  }
}

}  // namespace

void Server::serve_connection(int fd) {
  // A client that never reads our reply must not block this worker forever.
  struct timeval tv;
  tv.tv_sec = 5;
  tv.tv_usec = 0;
  if (setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv) != 0)
    log_error("setsockopt(SO_SNDTIMEO): %s", strerror(errno));
  if (cfg_.tcp_port > 0) {
    int one = 1;
    if (setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one) != 0)
      log_error("setsockopt(TCP_NODELAY): %s", strerror(errno));
  }

  std::string buf, line;
  for (;;) {
    ReadResult r = read_line(fd, &buf, &line, cfg_.idle_timeout_s);
    if (r == ReadResult::TooLong) {
      send_all(fd, "ERR LINE_TOO_LONG\n");
      return;
    }
    if (r != ReadResult::Line) return;  // EOF, timeout, shutdown or socket error

    bool close_after = false;
    std::string reply = engine_.execute(line, &close_after);
    if (is_verbose()) log_info("%s -> %s", line.c_str(), reply.c_str());
    reply.push_back('\n');
    if (!send_all(fd, reply)) return;
    if (close_after) return;
  }
}

// ------------------------------------------------------------------ main loop --

int Server::run() {
  ThreadPool pool(cfg_.workers, cfg_.queue_capacity, [this](int fd) { serve_connection(fd); });
  if (!pool.start()) return 1;
  log_info("ready: %zu workers, queue capacity %zu", cfg_.workers, cfg_.queue_capacity);

  while (!g_stop.load()) {
    struct pollfd p;
    p.fd = listen_fd_;
    p.events = POLLIN;
    p.revents = 0;
    int rc = poll(&p, 1, 200);  // wake up regularly to check g_stop
    if (rc < 0) {
      if (errno == EINTR) continue;
      log_error("poll: %s", strerror(errno));
      break;
    }
    if (rc == 0) continue;

    int fd = accept4(listen_fd_, nullptr, nullptr, SOCK_CLOEXEC);
    if (fd < 0) {
      if (errno == EINTR || errno == EAGAIN || errno == ECONNABORTED) continue;
      if (errno == EMFILE || errno == ENFILE) {  // out of file descriptors: back off
        log_error("accept: %s", strerror(errno));
        usleep(50 * 1000);
        continue;
      }
      log_error("accept: %s", strerror(errno));
      break;
    }
    if (!pool.submit(fd)) {
      send_all(fd, "ERR BUSY\n");
      if (close(fd) != 0 && errno != EINTR) log_error("close: %s", strerror(errno));
    }
  }

  log_info("shutting down: stopping workers");
  pool.shutdown();
  log_info("bye");
  return 0;
}

}  // namespace cb

// campusbookd - the CampusBook booking daemon (the OS core).
#include <getopt.h>
#include <unistd.h>

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>

#include "engine.h"
#include "protocol.h"
#include "server.h"

#ifndef CB_VERSION
#define CB_VERSION "0.1.0"
#endif

static void usage(FILE* out) {
  fputs(
      "campusbookd " CB_VERSION " - CampusBook booking daemon\n"
      "\n"
      "Usage: campusbookd [options]\n"
      "  --socket PATH        Unix socket to listen on (default /tmp/campusbook.sock)\n"
      "  --socket-mode OCTAL  permissions of the socket file (default 0660)\n"
      "  --tcp PORT           listen on TCP instead (fallback if the socket is awkward in Docker)\n"
      "  --bind ADDR          TCP bind address (default 127.0.0.1)\n"
      "  --workers N          worker threads, 1-64 (default 4)\n"
      "  --resources FILE     file with one resource id per line (# starts a comment)\n"
      "  --max-waitlist N     waiting requests allowed per slot (default 10)\n"
      "  --idle-timeout SEC   drop silent clients after SEC seconds (default 30)\n"
      "  --quiet              only log errors\n"
      "  --verbose            log every request and reply\n"
      "  --version, --help\n"
      "\n"
      "Demo-only switches (used to prove why the locks matter):\n"
      "  --unsafe-no-locks    DISABLE the per-resource booking locks (double bookings!)\n"
      "  --race-delay-us N    sleep N microseconds between the free-check and the claim\n",
      out);
}

static bool parse_long(const char* s, long lo, long hi, long* out) {
  char* end = nullptr;
  errno = 0;
  long v = strtol(s, &end, 10);
  if (errno != 0 || end == s || *end != '\0' || v < lo || v > hi) return false;
  *out = v;
  return true;
}

static bool load_resources(const std::string& path, cb::Engine& engine) {
  std::ifstream in(path);
  if (!in) {
    fprintf(stderr, "cannot open resources file %s: %s\n", path.c_str(), strerror(errno));
    return false;
  }
  std::string line;
  int n = 0, count = 0;
  while (std::getline(in, line)) {
    ++n;
    size_t hash = line.find('#');
    if (hash != std::string::npos) line.erase(hash);
    std::vector<std::string> t = cb::tokenize(line);
    if (t.empty()) continue;
    if (t.size() != 1 || !engine.add_resource(t[0])) {
      fprintf(stderr, "%s:%d: bad or duplicate resource id\n", path.c_str(), n);
      return false;
    }
    ++count;
  }
  cb::log_info("loaded %d resources from %s", count, path.c_str());
  return true;
}

int main(int argc, char** argv) {
  cb::ServerConfig scfg;
  cb::EngineConfig ecfg;
  std::string resources_file;

  enum { OPT_UNSAFE = 1000, OPT_DELAY, OPT_QUIET, OPT_VERBOSE, OPT_MODE };
  static const struct option opts[] = {
      {"socket", required_argument, nullptr, 's'},
      {"socket-mode", required_argument, nullptr, OPT_MODE},
      {"tcp", required_argument, nullptr, 't'},
      {"bind", required_argument, nullptr, 'b'},
      {"workers", required_argument, nullptr, 'w'},
      {"resources", required_argument, nullptr, 'r'},
      {"max-waitlist", required_argument, nullptr, 'm'},
      {"idle-timeout", required_argument, nullptr, 'i'},
      {"quiet", no_argument, nullptr, OPT_QUIET},
      {"verbose", no_argument, nullptr, OPT_VERBOSE},
      {"unsafe-no-locks", no_argument, nullptr, OPT_UNSAFE},
      {"race-delay-us", required_argument, nullptr, OPT_DELAY},
      {"version", no_argument, nullptr, 'v'},
      {"help", no_argument, nullptr, 'h'},
      {nullptr, 0, nullptr, 0}};

  int c;
  long v = 0;
  while ((c = getopt_long(argc, argv, "", opts, nullptr)) != -1) {
    switch (c) {
      case 's': scfg.socket_path = optarg; break;
      case OPT_MODE: {
        char* end = nullptr;
        long m = strtol(optarg, &end, 8);
        if (*optarg == '\0' || *end != '\0' || m < 0 || m > 0777) {
          fprintf(stderr, "bad --socket-mode\n");
          return 2;
        }
        scfg.socket_mode = static_cast<mode_t>(m);
        break;
      }
      case 't':
        if (!parse_long(optarg, 1, 65535, &v)) { fprintf(stderr, "bad --tcp port\n"); return 2; }
        scfg.tcp_port = static_cast<int>(v);
        break;
      case 'b': scfg.bind_addr = optarg; break;
      case 'w':
        if (!parse_long(optarg, 1, 64, &v)) { fprintf(stderr, "bad --workers (1-64)\n"); return 2; }
        scfg.workers = static_cast<size_t>(v);
        break;
      case 'r': resources_file = optarg; break;
      case 'm':
        if (!parse_long(optarg, 0, 100000, &v)) { fprintf(stderr, "bad --max-waitlist\n"); return 2; }
        ecfg.max_waitlist = static_cast<size_t>(v);
        break;
      case 'i':
        if (!parse_long(optarg, 1, 86400, &v)) { fprintf(stderr, "bad --idle-timeout\n"); return 2; }
        scfg.idle_timeout_s = static_cast<int>(v);
        break;
      case OPT_QUIET: cb::set_quiet(true); break;
      case OPT_VERBOSE: cb::set_verbose(true); break;
      case OPT_UNSAFE: ecfg.use_locks = false; break;
      case OPT_DELAY:
        if (!parse_long(optarg, 0, 1000000, &v)) { fprintf(stderr, "bad --race-delay-us\n"); return 2; }
        ecfg.race_delay_us = static_cast<unsigned>(v);
        break;
      case 'v': printf("campusbookd " CB_VERSION "\n"); return 0;
      case 'h': usage(stdout); return 0;
      default: usage(stderr); return 2;
    }
  }
  if (optind != argc) {
    usage(stderr);
    return 2;
  }

  cb::Engine engine(ecfg);
  if (!resources_file.empty() && !load_resources(resources_file, engine)) return 2;
  if (!ecfg.use_locks) cb::log_info("WARNING: running WITHOUT booking locks (demo mode)");

  cb::install_signal_handlers();
  cb::Server server(engine, scfg);
  if (!server.open_listener()) return 1;
  cb::log_info("pid %ld", static_cast<long>(getpid()));
  return server.run();
}

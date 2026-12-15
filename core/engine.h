// engine.h - the booking engine: all the rules, none of the networking.
//
// The server hands every received line to Engine::execute() from one of several
// worker threads at the same time, so everything in here is thread-safe.
//
// LOCK HIERARCHY (this is what prevents deadlock; explain it in the viva):
//   1. Resource::booking_lock of every resource a request needs, always taken in
//      ASCENDING resource id (the id list is sorted by the protocol parser).
//      Two bundle requests therefore can never wait on each other in a circle.
//   2. "Leaf" locks, each taken alone and never nested inside each other:
//      Resource::table_lock_, bookings_mu_, tickets_mu_, registry_mu_.
// Rule: while holding a leaf lock, never try to take anything else.
#pragma once

#include <atomic>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

#include "resource.h"
#include "util.h"

namespace cb {

struct EngineConfig {
  bool use_locks = true;        // false = demo mode that shows double bookings
  unsigned race_delay_us = 0;   // sleep between "slot is free" and "claim it"
  size_t max_waitlist = 10;     // waiting requests allowed per slot
};

class Engine {
 public:
  explicit Engine(const EngineConfig& cfg) : cfg_(cfg) {}

  // Register a resource. False if it already exists or the id is malformed.
  bool add_resource(const std::string& id);

  // Run one protocol line and return the one-line reply (without '\n').
  // Sets *close_after when the client asked to disconnect.
  std::string execute(const std::string& line, bool* close_after);

 private:
  struct Booking {
    int id = 0;
    int user = 0;
    std::vector<std::string> resources;
    std::string date;
    int date_key = 0;
    int hour = 0;
  };
  enum class TicketState { Waiting, Granted, Cancelled };
  struct Ticket {
    int user = 0;
    TicketState state = TicketState::Waiting;
    int booking_id = 0;
  };
  enum class Kind { Granted, Waitlisted, Full, Requeued, TicketCancelled };
  struct Outcome {
    Kind kind;
    int number;  // booking id or ticket number
  };

  // Command handlers (each returns the reply line).
  std::string cmd_book(const std::vector<std::string>& t);
  std::string cmd_cancel(const std::vector<std::string>& t);
  std::string cmd_status(const std::vector<std::string>& t);
  std::string cmd_leave(const std::vector<std::string>& t);
  std::string cmd_show(const std::vector<std::string>& t);
  std::string cmd_resources();
  std::string cmd_addres(const std::vector<std::string>& t);
  std::string cmd_stats();
  std::string cmd_restore(const std::vector<std::string>& t);
  std::string cmd_info();

  // Core algorithm: try to book every resource of `e` at once.
  // is_retry = true when `e` is a waiter being promoted from a waitlist.
  Outcome try_commit(WaitEntry& e, bool is_retry);
  // A slot was freed: give it to the first waiter that can now be satisfied.
  void promote_slot(Resource* r, long key);

  Resource* find_resource(const std::string& id);
  bool resolve(const std::vector<std::string>& ids, std::vector<Resource*>* out,
               std::string* missing);
  void lock_all(const std::vector<Resource*>& rs);
  void unlock_all(const std::vector<Resource*>& rs);
  bool ticket_is_waiting(int ticket);
  bool claim_ticket(int ticket, int booking_id);

  EngineConfig cfg_;
  const long long boot_id_ = now_ms();  // changes on every start; see INFO
  static long long now_ms();

  Mutex registry_mu_;  // guards resources_ (the map itself)
  std::unordered_map<std::string, std::unique_ptr<Resource>> resources_;

  Mutex bookings_mu_;  // guards bookings_
  std::map<int, Booking> bookings_;

  Mutex tickets_mu_;   // guards tickets_
  std::map<int, Ticket> tickets_;

  std::atomic<int> next_booking_{0};
  std::atomic<int> next_ticket_{0};
  std::atomic<long> granted_{0};
  std::atomic<long> cancelled_{0};
  std::atomic<long> double_bookings_{0};  // slots claimed while already taken
};

}  // namespace cb

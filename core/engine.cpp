#include "engine.h"

#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdio>

#include "protocol.h"

namespace cb {

// ---------------------------------------------------------------- resources --

bool Engine::add_resource(const std::string& id) {
  if (!valid_resource_id(id)) return false;
  Guard g(registry_mu_);
  if (resources_.count(id)) return false;
  resources_[id].reset(new Resource(id));
  return true;
}

Resource* Engine::find_resource(const std::string& id) {
  Guard g(registry_mu_);
  auto it = resources_.find(id);
  // Resources are never removed, so the pointer stays valid after we unlock.
  return it == resources_.end() ? nullptr : it->second.get();
}

bool Engine::resolve(const std::vector<std::string>& ids, std::vector<Resource*>* out,
                     std::string* missing) {
  out->clear();
  for (const std::string& id : ids) {
    Resource* r = find_resource(id);
    if (!r) {
      *missing = id;
      return false;
    }
    out->push_back(r);
  }
  return true;  // same order as `ids`, which is already sorted ascending
}

// Take every booking lock in ascending id order (the vector is already sorted).
void Engine::lock_all(const std::vector<Resource*>& rs) {
  if (!cfg_.use_locks) return;
  for (Resource* r : rs) r->booking_lock.lock();
}

void Engine::unlock_all(const std::vector<Resource*>& rs) {
  if (!cfg_.use_locks) return;
  for (auto it = rs.rbegin(); it != rs.rend(); ++it) (*it)->booking_lock.unlock();
}

// ------------------------------------------------------------------ tickets --

bool Engine::ticket_is_waiting(int ticket) {
  Guard g(tickets_mu_);
  auto it = tickets_.find(ticket);
  return it != tickets_.end() && it->second.state == TicketState::Waiting;
}

// Atomically turn a Waiting ticket into Granted. False if the user left the list.
bool Engine::claim_ticket(int ticket, int booking_id) {
  Guard g(tickets_mu_);
  auto it = tickets_.find(ticket);
  if (it == tickets_.end() || it->second.state != TicketState::Waiting) return false;
  it->second.state = TicketState::Granted;
  it->second.booking_id = booking_id;
  return true;
}

// ------------------------------------------------------------ core algorithm --

Engine::Outcome Engine::try_commit(WaitEntry& e, bool is_retry) {
  std::vector<Resource*> rs;
  std::string missing;
  if (!resolve(e.resources, &rs, &missing)) return {Kind::TicketCancelled, e.ticket};
  const long key = slot_key(e.date_key, e.hour);

  lock_all(rs);  // ---- critical section: nobody else can touch these resources

  Resource* blocker = nullptr;
  for (Resource* r : rs) {
    if (r->holder(key) != 0) {
      blocker = r;  // the lowest-id resource that is taken
      break;
    }
  }

  if (blocker == nullptr) {
    // Every resource is free: take all of them, or (below) none of them.
    if (cfg_.race_delay_us > 0) usleep(cfg_.race_delay_us);  // widen the race window

    // A waiter that already left the list is dropped before it uses up a booking id.
    if (e.ticket != 0 && !ticket_is_waiting(e.ticket)) {
      unlock_all(rs);
      return {Kind::TicketCancelled, e.ticket};
    }
    int id = ++next_booking_;
    // claim_ticket repeats the check atomically, in case LEAVE ran in between.
    if (e.ticket != 0 && !claim_ticket(e.ticket, id)) {
      unlock_all(rs);
      return {Kind::TicketCancelled, e.ticket};
    }
    for (Resource* r : rs) {
      if (r->set_holder(key, id) != 0) ++double_bookings_;  // only possible without locks
    }
    Booking b;
    b.id = id;
    b.user = e.user;
    b.resources = e.resources;
    b.date = e.date;
    b.date_key = e.date_key;
    b.hour = e.hour;
    {
      Guard g(bookings_mu_);
      bookings_[id] = std::move(b);
    }
    unlock_all(rs);
    ++granted_;
    return {Kind::Granted, id};
  }

  // Something is taken. The waiter must be queued BEFORE we unlock, otherwise a
  // cancel could free the slot in the gap, find an empty waitlist and we would
  // wait forever for a slot that is already free (a "lost wakeup").
  if (is_retry) {
    blocker->enqueue(key, e, 0, /*front=*/true);  // keep its place in line
    unlock_all(rs);
    return {Kind::Requeued, e.ticket};
  }

  int ticket = ++next_ticket_;
  e.ticket = ticket;
  {
    Guard g(tickets_mu_);
    Ticket t;
    t.user = e.user;
    tickets_[ticket] = t;
  }
  if (!blocker->enqueue(key, e, cfg_.max_waitlist, /*front=*/false)) {
    unlock_all(rs);
    Guard g(tickets_mu_);
    tickets_.erase(ticket);  // nobody has seen this ticket number yet
    return {Kind::Full, 0};
  }
  unlock_all(rs);
  return {Kind::Waitlisted, ticket};
}

void Engine::promote_slot(Resource* r, long key) {
  for (;;) {
    WaitEntry e;
    {
      std::vector<Resource*> just_r{r};
      lock_all(just_r);
      bool take = (r->holder(key) == 0) && r->pop_waiter(key, &e);
      unlock_all(just_r);
      if (!take) return;  // slot got taken again, or nobody is waiting
    }
    Outcome o = try_commit(e, /*is_retry=*/true);
    if (o.kind == Kind::Granted) return;
    // Requeued: this waiter needs another resource too and moved to that queue.
    // TicketCancelled: the user left. Either way this slot is still free, so
    // offer it to the next waiter.
  }
}

// ----------------------------------------------------------------- commands --

std::string Engine::cmd_book(const std::vector<std::string>& t) {
  // BOOK <user_id> <res1[,res2,...]> <yyyy-mm-dd> <hour>
  if (t.size() != 5) return "ERR BAD_ARGS usage: BOOK <user> <res[,res]> <date> <hour>";
  long user = 0, hour = 0;
  if (!parse_uint(t[1], 1000000000, &user) || user == 0) return "ERR BAD_ARGS user";
  std::vector<std::string> ids;
  std::string why;
  if (!parse_resource_list(t[2], &ids, &why)) return "ERR BAD_ARGS " + why;
  WaitEntry e;
  if (!parse_date(t[3], &e.date_key)) return "ERR BAD_DATE";
  if (!parse_uint(t[4], 99, &hour) || hour < kFirstHour || hour > kLastHour)
    return "ERR BAD_HOUR";

  std::vector<Resource*> rs;
  std::string missing;
  if (!resolve(ids, &rs, &missing)) return "ERR UNKNOWN_RESOURCE " + missing;

  e.user = static_cast<int>(user);
  e.resources = ids;
  e.date = t[3];
  e.hour = static_cast<int>(hour);

  Outcome o = try_commit(e, /*is_retry=*/false);
  switch (o.kind) {
    case Kind::Granted: return "OK " + std::to_string(o.number);
    case Kind::Waitlisted: return "WAITLIST " + std::to_string(o.number);
    case Kind::Full: return "FULL";
    default: return "ERR INTERNAL";
  }
}

std::string Engine::cmd_cancel(const std::vector<std::string>& t) {
  // CANCEL <user_id> <booking_id>      (user 0 = admin, may cancel anything)
  if (t.size() != 3) return "ERR BAD_ARGS usage: CANCEL <user> <booking>";
  long user = 0, id = 0;
  if (!parse_uint(t[1], 1000000000, &user)) return "ERR BAD_ARGS user";
  if (!parse_uint(t[2], 2000000000, &id) || id == 0) return "ERR BAD_ARGS booking";

  Booking b;
  {
    Guard g(bookings_mu_);
    auto it = bookings_.find(static_cast<int>(id));
    if (it == bookings_.end()) return "ERR NOTFOUND";
    if (user != 0 && it->second.user != user) return "ERR FORBIDDEN";
    b = std::move(it->second);
    bookings_.erase(it);  // we now own this cancellation; a second CANCEL sees NOTFOUND
  }

  std::vector<Resource*> rs;
  std::string missing;
  resolve(b.resources, &rs, &missing);
  const long key = slot_key(b.date_key, b.hour);

  // Phase 1: free the slots while holding their locks (ascending order).
  lock_all(rs);
  for (Resource* r : rs) {
    if (r->holder(key) == b.id) r->clear_holder(key);
  }
  unlock_all(rs);
  ++cancelled_;

  // Phase 2: with no locks held, offer each freed slot to its waitlist.
  // (Holding our locks while taking other resources' locks would break the order.)
  for (Resource* r : rs) promote_slot(r, key);
  return "OK";
}

std::string Engine::cmd_status(const std::vector<std::string>& t) {
  // STATUS <ticket>
  if (t.size() != 2) return "ERR BAD_ARGS usage: STATUS <ticket>";
  long ticket = 0;
  if (!parse_uint(t[1], 2000000000, &ticket)) return "ERR BAD_ARGS ticket";
  Guard g(tickets_mu_);
  auto it = tickets_.find(static_cast<int>(ticket));
  if (it == tickets_.end()) return "ERR NOTFOUND";
  switch (it->second.state) {
    case TicketState::Waiting: return "WAITING";
    case TicketState::Granted: return "OK " + std::to_string(it->second.booking_id);
    case TicketState::Cancelled: return "CANCELLED";
  }
  return "ERR INTERNAL";
}

std::string Engine::cmd_leave(const std::vector<std::string>& t) {
  // LEAVE <user_id> <ticket>: give up waiting. The entry is dropped lazily when it
  // reaches the front of its queue (see claim_ticket).
  if (t.size() != 3) return "ERR BAD_ARGS usage: LEAVE <user> <ticket>";
  long user = 0, ticket = 0;
  if (!parse_uint(t[1], 1000000000, &user)) return "ERR BAD_ARGS user";
  if (!parse_uint(t[2], 2000000000, &ticket)) return "ERR BAD_ARGS ticket";
  Guard g(tickets_mu_);
  auto it = tickets_.find(static_cast<int>(ticket));
  if (it == tickets_.end()) return "ERR NOTFOUND";
  if (user != 0 && it->second.user != user) return "ERR FORBIDDEN";
  if (it->second.state != TicketState::Waiting) return "ERR NOT_WAITING";
  it->second.state = TicketState::Cancelled;
  return "OK";
}

std::string Engine::cmd_show(const std::vector<std::string>& t) {
  // SHOW <resource> <date>  ->  OK <count> <hour>:<booking> ...
  if (t.size() != 3) return "ERR BAD_ARGS usage: SHOW <resource> <date>";
  if (!valid_resource_id(t[1])) return "ERR BAD_ARGS resource";
  int date_key = 0;
  if (!parse_date(t[2], &date_key)) return "ERR BAD_DATE";
  Resource* r = find_resource(t[1]);
  if (!r) return "ERR UNKNOWN_RESOURCE " + t[1];
  auto view = r->day_view(date_key);
  std::string out = "OK " + std::to_string(view.size());
  for (auto& hb : view) out += " " + std::to_string(hb.first) + ":" + std::to_string(hb.second);
  return out;
}

std::string Engine::cmd_resources() {
  std::vector<std::string> ids;
  {
    Guard g(registry_mu_);
    for (auto& kv : resources_) ids.push_back(kv.first);
  }
  std::sort(ids.begin(), ids.end());
  std::string out = "OK " + std::to_string(ids.size());
  for (auto& id : ids) out += " " + id;
  return out;
}

std::string Engine::cmd_addres(const std::vector<std::string>& t) {
  if (t.size() != 2) return "ERR BAD_ARGS usage: ADDRES <id>";
  if (!valid_resource_id(t[1])) return "ERR BAD_ARGS resource";
  return add_resource(t[1]) ? "OK" : "ERR EXISTS";
}

std::string Engine::cmd_restore(const std::vector<std::string>& t) {
  // RESTORE <booking_id> <user_id> <res1[,res2,...]> <yyyy-mm-dd> <hour>
  // Sprint 2: used by the backend after a core restart to put a booking that is
  // stored in MySQL back into memory under its ORIGINAL id. Same checks as BOOK,
  // but it never waitlists: a slot that is already taken is a conflict.
  if (t.size() != 6)
    return "ERR BAD_ARGS usage: RESTORE <booking> <user> <res[,res]> <date> <hour>";
  long id = 0, user = 0, hour = 0;
  if (!parse_uint(t[1], 2000000000, &id) || id == 0) return "ERR BAD_ARGS booking";
  if (!parse_uint(t[2], 1000000000, &user) || user == 0) return "ERR BAD_ARGS user";
  std::vector<std::string> ids;
  std::string why;
  if (!parse_resource_list(t[3], &ids, &why)) return "ERR BAD_ARGS " + why;
  int date_key = 0;
  if (!parse_date(t[4], &date_key)) return "ERR BAD_DATE";
  if (!parse_uint(t[5], 99, &hour) || hour < kFirstHour || hour > kLastHour)
    return "ERR BAD_HOUR";

  std::vector<Resource*> rs;
  std::string missing;
  if (!resolve(ids, &rs, &missing)) return "ERR UNKNOWN_RESOURCE " + missing;
  const long key = slot_key(date_key, static_cast<int>(hour));

  lock_all(rs);  // same ascending lock order as BOOK
  for (Resource* r : rs) {
    if (r->holder(key) != 0) {
      unlock_all(rs);
      return "ERR CONFLICT";
    }
  }
  {
    Guard g(bookings_mu_);
    if (bookings_.count(static_cast<int>(id))) {
      unlock_all(rs);
      return "ERR EXISTS";
    }
    Booking b;
    b.id = static_cast<int>(id);
    b.user = static_cast<int>(user);
    b.resources = ids;
    b.date = t[4];
    b.date_key = date_key;
    b.hour = static_cast<int>(hour);
    bookings_[b.id] = std::move(b);
  }
  for (Resource* r : rs) r->set_holder(key, static_cast<int>(id));
  unlock_all(rs);

  // New bookings must never reuse a restored id: raise the counter to at least `id`.
  int cur = next_booking_.load();
  while (cur < id && !next_booking_.compare_exchange_weak(cur, static_cast<int>(id))) {
  }
  return "OK";
}

long long Engine::now_ms() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::system_clock::now().time_since_epoch())
      .count();
}

std::string Engine::cmd_info() {
  // INFO -> OK boot=<ms since epoch at start> pid=<pid> protocol=2
  // The backend remembers `boot`; a different value means the core restarted and
  // lost its memory, so the backend must RESTORE its bookings from MySQL.
  return "OK boot=" + std::to_string(boot_id_) + " pid=" + std::to_string(getpid()) +
         " protocol=2";
}

std::string Engine::cmd_stats() {
  size_t active = 0, waiting = 0, nres = 0;
  {
    Guard g(bookings_mu_);
    active = bookings_.size();
  }
  {
    Guard g(tickets_mu_);
    for (auto& kv : tickets_)
      if (kv.second.state == TicketState::Waiting) ++waiting;
  }
  {
    Guard g(registry_mu_);
    nres = resources_.size();
  }
  char buf[256];
  snprintf(buf, sizeof buf,
           "OK resources=%zu active=%zu waiting=%zu granted=%ld cancelled=%ld "
           "double_bookings=%ld locks=%s",
           nres, active, waiting, granted_.load(), cancelled_.load(),
           double_bookings_.load(), cfg_.use_locks ? "on" : "off");
  return buf;
}

std::string Engine::execute(const std::string& line, bool* close_after) {
  *close_after = false;
  std::vector<std::string> t = tokenize(line);
  if (t.empty()) return "ERR EMPTY";
  const std::string verb = to_upper(t[0]);

  if (verb == "PING") return "PONG";
  if (verb == "QUIT") {
    *close_after = true;
    return "OK BYE";
  }
  if (verb == "BOOK") return cmd_book(t);
  if (verb == "CANCEL") return cmd_cancel(t);
  if (verb == "STATUS") return cmd_status(t);
  if (verb == "LEAVE") return cmd_leave(t);
  if (verb == "SHOW") return cmd_show(t);
  if (verb == "RESOURCES") return cmd_resources();
  if (verb == "ADDRES") return cmd_addres(t);
  if (verb == "STATS") return cmd_stats();
  if (verb == "RESTORE") return cmd_restore(t);
  if (verb == "INFO") return cmd_info();
  return "ERR UNKNOWN_COMMAND";
}

}  // namespace cb

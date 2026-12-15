// resource.h - one bookable thing (a lab, a projector, a laptop) and its slots.
//
// Time is split into one-hour slots. A slot is identified by a single number
//   key = yyyymmdd * 100 + hour        e.g. 2026-12-14 at 10:00 -> 2026121410
// and holds the id of the booking that owns it (0 = free) plus a FIFO waitlist.
//
// TWO LOCKS PER RESOURCE (explain this one in the viva):
//   booking_lock  The logical lock. A booking thread holds it while it CHECKS that
//                 a slot is free and CLAIMS it, so no other thread can slip in
//                 between. This is the lock the demo can switch off
//                 (--unsafe-no-locks) to show double bookings.
//   table_lock_   A tiny internal lock that only protects the std::map itself,
//                 because std::map is not safe for concurrent use. Every method
//                 below takes it, so the map can never be corrupted even when
//                 the demo switches booking_lock off.
#pragma once

#include <deque>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include "util.h"

namespace cb {

// A booking request that could not be granted yet (or is being retried).
struct WaitEntry {
  int ticket = 0;
  int user = 0;
  std::vector<std::string> resources;  // sorted ascending: the lock order
  std::string date;                    // "2026-12-14", kept for replies
  int date_key = 0;                    // 20261214
  int hour = 0;
};

constexpr long slot_key(int date_key, int hour) {
  return static_cast<long>(date_key) * 100 + hour;
}

class Resource {
 public:
  explicit Resource(std::string id) : id_(std::move(id)) {}
  const std::string& id() const { return id_; }

  Mutex booking_lock;

  // Booking id that owns the slot, or 0 when it is free.
  int holder(long key);
  // Claim a slot. Returns the PREVIOUS holder (non-zero means a double booking).
  int set_holder(long key, int booking_id);
  // Free a slot. The waitlist is kept.
  void clear_holder(long key);

  // Append to the slot's waitlist (or push to the front when `front` is true, which
  // is how a retried request keeps its place in line). A new request is refused
  // when the list already holds `cap` entries.
  bool enqueue(long key, const WaitEntry& entry, size_t cap, bool front);
  // Remove the oldest waiter of a slot. False when nobody is waiting.
  bool pop_waiter(long key, WaitEntry* out);

  // (hour, booking id) for every taken slot on one day, ordered by hour.
  std::vector<std::pair<int, int>> day_view(int date_key);

 private:
  struct Slot {
    int booking_id = 0;
    std::deque<WaitEntry> waitlist;  // std::queue cannot push_front, deque can
  };
  void erase_if_idle(std::map<long, Slot>::iterator it);

  std::string id_;
  Mutex table_lock_;
  std::map<long, Slot> slots_;
};

}  // namespace cb

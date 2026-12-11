#include "resource.h"

namespace cb {

int Resource::holder(long key) {
  Guard g(table_lock_);
  auto it = slots_.find(key);
  return it == slots_.end() ? 0 : it->second.booking_id;
}

int Resource::set_holder(long key, int booking_id) {
  Guard g(table_lock_);
  Slot& s = slots_[key];
  int previous = s.booking_id;
  s.booking_id = booking_id;
  return previous;
}

void Resource::clear_holder(long key) {
  Guard g(table_lock_);
  auto it = slots_.find(key);
  if (it == slots_.end()) return;
  it->second.booking_id = 0;
  erase_if_idle(it);
}

bool Resource::enqueue(long key, const WaitEntry& entry, size_t cap, bool front) {
  Guard g(table_lock_);
  Slot& s = slots_[key];
  if (front) {
    s.waitlist.push_front(entry);
    return true;
  }
  if (s.waitlist.size() >= cap) {
    erase_if_idle(slots_.find(key));
    return false;
  }
  s.waitlist.push_back(entry);
  return true;
}

bool Resource::pop_waiter(long key, WaitEntry* out) {
  Guard g(table_lock_);
  auto it = slots_.find(key);
  if (it == slots_.end() || it->second.waitlist.empty()) return false;
  *out = std::move(it->second.waitlist.front());
  it->second.waitlist.pop_front();
  erase_if_idle(it);
  return true;
}

std::vector<std::pair<int, int>> Resource::day_view(int date_key) {
  Guard g(table_lock_);
  std::vector<std::pair<int, int>> out;
  long lo = slot_key(date_key, 0);
  long hi = slot_key(date_key, 99);
  for (auto it = slots_.lower_bound(lo); it != slots_.end() && it->first <= hi; ++it) {
    if (it->second.booking_id != 0)
      out.emplace_back(static_cast<int>(it->first - lo), it->second.booking_id);
  }
  return out;
}

// Keep the map small: drop a slot nobody holds and nobody waits for.
// Caller already holds table_lock_.
void Resource::erase_if_idle(std::map<long, Slot>::iterator it) {
  if (it != slots_.end() && it->second.booking_id == 0 && it->second.waitlist.empty())
    slots_.erase(it);
}

}  // namespace cb

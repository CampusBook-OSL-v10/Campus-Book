// protocol.h - parsing and validation of the text protocol.
//
// One request per line, one reply per line. See docs/protocol.md.
// Everything here is pure string handling with no shared state, so it is safe
// to call from any thread.
#pragma once

#include <string>
#include <vector>

namespace cb {

constexpr int kFirstHour = 8;          // first bookable slot starts at 08:00
constexpr int kLastHour = 17;          // last slot is 17:00-18:00
constexpr size_t kMaxResourcesPerBooking = 8;
constexpr size_t kMaxLineLength = 1024;

// Split on spaces and tabs. A trailing '\r' (from telnet or Windows) is dropped.
std::vector<std::string> tokenize(const std::string& line);

// "10" -> 10. Only plain digits are accepted (no sign, no spaces, no overflow).
bool parse_uint(const std::string& s, long max_value, long* out);

// "2026-12-14" -> 20261214. Rejects impossible dates such as 2026-02-30.
bool parse_date(const std::string& s, int* yyyymmdd);

// Letters, digits, '_' and '-', 1 to 32 characters.
bool valid_resource_id(const std::string& s);

// "PROJ2,LAB1" -> {"LAB1","PROJ2"} (sorted, ascending). Returns false when an id
// is malformed, the list is empty/too long, or an id appears twice.
// Sorting here is what makes the fixed lock order possible later on.
bool parse_resource_list(const std::string& s, std::vector<std::string>* out,
                         std::string* error);

std::string to_upper(std::string s);

}  // namespace cb

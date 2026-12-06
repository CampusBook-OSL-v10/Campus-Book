#include "protocol.h"

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cstdlib>

namespace cb {

std::vector<std::string> tokenize(const std::string& line) {
  std::vector<std::string> out;
  std::string cur;
  for (char c : line) {
    if (c == ' ' || c == '\t' || c == '\r') {
      if (!cur.empty()) {
        out.push_back(cur);
        cur.clear();
      }
    } else {
      cur.push_back(c);
    }
  }
  if (!cur.empty()) out.push_back(cur);
  return out;
}

bool parse_uint(const std::string& s, long max_value, long* out) {
  if (s.empty() || s.size() > 12) return false;
  for (char c : s) {
    if (!std::isdigit(static_cast<unsigned char>(c))) return false;
  }
  errno = 0;
  long v = std::strtol(s.c_str(), nullptr, 10);
  if (errno != 0 || v > max_value) return false;
  *out = v;
  return true;
}

static bool is_leap(int y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }

bool parse_date(const std::string& s, int* yyyymmdd) {
  if (s.size() != 10 || s[4] != '-' || s[7] != '-') return false;
  for (size_t i = 0; i < s.size(); ++i) {
    if (i == 4 || i == 7) continue;
    if (!std::isdigit(static_cast<unsigned char>(s[i]))) return false;
  }
  int y = std::atoi(s.substr(0, 4).c_str());
  int m = std::atoi(s.substr(5, 2).c_str());
  int d = std::atoi(s.substr(8, 2).c_str());
  if (y < 2000 || y > 2100 || m < 1 || m > 12 || d < 1) return false;
  static const int days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  int max_d = days[m - 1] + ((m == 2 && is_leap(y)) ? 1 : 0);
  if (d > max_d) return false;
  *yyyymmdd = y * 10000 + m * 100 + d;
  return true;
}

bool valid_resource_id(const std::string& s) {
  if (s.empty() || s.size() > 32) return false;
  for (char c : s) {
    unsigned char u = static_cast<unsigned char>(c);
    if (!std::isalnum(u) && c != '_' && c != '-') return false;
  }
  return true;
}

bool parse_resource_list(const std::string& s, std::vector<std::string>* out,
                         std::string* error) {
  std::vector<std::string> ids;
  std::string cur;
  for (size_t i = 0; i <= s.size(); ++i) {
    if (i == s.size() || s[i] == ',') {
      if (!valid_resource_id(cur)) {
        *error = "bad resource id";
        return false;
      }
      ids.push_back(cur);
      cur.clear();
    } else {
      cur.push_back(s[i]);
    }
  }
  if (ids.size() > kMaxResourcesPerBooking) {
    *error = "too many resources";
    return false;
  }
  std::sort(ids.begin(), ids.end());
  if (std::adjacent_find(ids.begin(), ids.end()) != ids.end()) {
    *error = "duplicate resource";
    return false;
  }
  *out = std::move(ids);
  return true;
}

std::string to_upper(std::string s) {
  for (char& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
  return s;
}

}  // namespace cb

#pragma once
#include <stdint.h>
#include <math.h>
#include <stdio.h>

namespace repair {
enum State { Unknown, Normal, Fault };
inline const char *label(State s) {
  return s == Fault ? "FAULT" : s == Normal ? "NORMAL" : "UNKNOWN";
}
struct Reading {
  State state = Unknown;
  bool valid = false;
};

struct Buttons : Reading {
  unsigned candidate = 99;
  uint32_t since = 0;
  bool armed = false;

  void sample(uint32_t now, bool trip, bool reset, bool safe, bool healthy,
              uint32_t debounce) {
    valid = false;
    if (!healthy || !debounce) {
      armed = false;
      candidate = 99;
      return;
    }
    unsigned bits = trip | (reset << 1) | (safe << 2);
    if (trip || !safe) armed = false;
    if (bits != candidate) {
      candidate = bits;
      since = now;
      return;
    }
    if (now - since < debounce) return;
    if (trip) state = Fault;
    else if (!reset && safe) {
      armed = true;
      if (state == Unknown) state = Normal;
    } else if (reset && armed && safe) {
      armed = false;
      if (state == Fault) state = Normal;
    }
    valid = state != Unknown && (state == Fault || safe);
  }
};

struct Calibration {
  int low, high, direction;
  double dark, clean, recover, dirty, alpha;
  unsigned count;
};
struct Window : Reading {
  double filtered = NAN, loss = NAN;
  State pending = Unknown;
  unsigned streak = 0;

  void sample(int raw, bool healthy, const Calibration &c) {
    double light = (raw - c.dark) * c.direction;
    double base = (c.clean - c.dark) * c.direction;
    if (!(healthy && (c.direction == 1 || c.direction == -1) &&
          raw > c.low && raw < c.high && c.clean > c.low && c.clean < c.high &&
          isfinite(base) && base > 0 && light >= 0 && c.count &&
          c.alpha > 0 && c.alpha <= 1 && c.recover >= 0 &&
          c.recover < c.dirty && c.dirty <= 100)) {
      valid = false;
      filtered = loss = NAN;
      streak = 0;
      return;
    }
    filtered = isnan(filtered) ? light : filtered + c.alpha * (light - filtered);
    loss = 100 * (1 - filtered / base);
    State next = loss >= c.dirty ? Fault : loss <= c.recover ? Normal : Unknown;
    if (next != pending || next == Unknown) streak = 0;
    pending = next;
    if (next != Unknown && streak < c.count && ++streak == c.count) state = next;
    valid = state == Fault || (next == Normal && streak == c.count);
  }
};

struct Frames {
  char event[80] = {};
  unsigned long long sequence = 0;
  bool due = false;

  void observe(State state, const char *id, const char *boot) {
    ++sequence;
    if (state == Fault && !event[0]) {
      snprintf(event, sizeof event, "%s-%s-%llu", id, boot, sequence);
      due = true;
    } else if (state == Normal) {
      event[0] = 0;
      due = false;
    }
  }

  bool encode(char *out, size_t size, bool fault, const Reading &r,
              const char *id, const char *boot, const char *utc,
              const char *mode, const char *data, unsigned priority) const {
    if (!utc || r.state == Unknown || (fault && (!due || !r.valid))) return false;
    char identity[144] = {}, rank[40] = {};
    if (r.state == Fault)
      snprintf(identity, sizeof identity, ",\"event_id\":\"%s\",\"error_code\":\"E20%c\"", event, id[4]);
    if (fault) snprintf(rank, sizeof rank, ",\"priority\":%u", priority);
    int n = snprintf(out, size,
      "{\"equipment_id\":\"%s\",\"boot_id\":\"%s\",\"sequence\":%llu,"
      "\"timestamp\":\"%s\",\"execution_mode\":\"%s\",\"status\":\"%s\","
      "\"sensor_valid\":%s,\"sensor_data\":%s%s%s}",
      id, boot, sequence, utc, mode, label(r.state), r.valid ? "true" : "false",
      data, identity, rank);
    return n > 0 && (size_t)n < size;
  }
};
}

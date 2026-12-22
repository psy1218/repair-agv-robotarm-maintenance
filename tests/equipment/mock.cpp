#include "../../equipment/Repair/Logic.h"
#include <assert.h>
#include <string.h>
using namespace repair;

void wire(const char *id) {
  Frames f;
  char buf[640];
  Reading r;
  auto send = [&](bool fault) {
    return f.encode(buf, sizeof buf, fault, r, id, "boot1",
                    "2026-12-20T07:00:00Z", "SIMULATION", "{}", 2);
  };
  assert(!send(false));
  r.state = Fault;
  r.valid = true;
  f.observe(r.state, id, "boot1");
  assert(send(false)); puts(buf);
  assert(send(true)); puts(buf);
  Frames restored;
  strcpy(restored.event, f.event);
  restored.observe(Fault, id, "boot2");
  assert(!restored.due && !strcmp(restored.event, f.event));
  Frames offline = f;
  offline.observe(Normal, id, "boot1");
  assert(!offline.due && !offline.event[0]);
  // Offline / enqueue failed. Reconnect before recovery.
  f.observe(r.state, id, "boot1");
  assert(send(true)); puts(buf);
  f.due = false;
  assert(!send(true));
  r.valid = false;
  f.observe(r.state, id, "boot1");
  assert(send(false)); puts(buf);
  r.valid = true;
  r.state = Normal;
  f.observe(r.state, id, "boot1");
  assert(send(false)); puts(buf);
  assert(!f.event[0]);
  Frames reboot;
  reboot.observe(Fault, id, "boot2");
  assert(strstr(reboot.event, "boot2"));
}

int main() {
  Buttons b;
  auto step = [&](unsigned t, bool trip, bool reset, bool safe = true) {
    b.sample(t, trip, reset, safe, true, 10);
  };
  step(0,0,0); step(10,0,0);
  assert(b.state == Normal);
  step(11,0,1); step(21,0,1);
  assert(b.state == Normal);
  step(22,1,0); step(23,0,0); step(24,1,0); step(33,1,0);
  assert(b.state == Normal && !b.valid);
  step(34,1,0);
  assert(b.state == Fault);
  step(35,0,1,false); step(45,0,1,false); step(46,0,1); step(56,0,1);
  assert(b.state == Fault);
  step(57,0,0); step(67,0,0); step(68,0,1); step(78,0,1); step(90,0,1);
  assert(b.state == Normal && b.valid);
  // A diagnostic failure cancels an armed reset, even across millis rollover.
  Buttons latched;
  latched.state = Fault;
  latched.sample(UINT32_MAX - 5, false, false, true, true, 10);
  latched.sample(4, false, false, true, true, 10);
  assert(latched.armed);
  latched.sample(5, false, true, true, false, 10);
  assert(!latched.valid && !latched.armed);
  latched.sample(6, false, true, true, true, 10);
  latched.sample(16, false, true, true, true, 10);
  assert(latched.state == Fault);
  latched.sample(17, true, true, true, true, 10);
  latched.sample(27, true, true, true, true, 10);
  assert(latched.state == Fault);

  Window w;
  Calibration c = {0, 200, 1, 0, 100, 10, 30, 1, 2};
  auto read = [&](int raw, bool ok = true) { w.sample(raw, ok, c); };
  read(0); read(200); read(100,false);
  assert(!w.valid && w.state == Unknown);
  read(100); read(100);
  assert(w.valid && w.state == Normal);
  read(100,false);
  read(100);
  assert(!w.valid && w.state == Normal);
  read(100);
  assert(w.valid);
  read(80);
  read(100);
  assert(!w.valid);
  read(100);
  assert(w.valid);
  read(69); read(71); read(69);
  assert(w.state == Normal);
  read(69);
  assert(w.state == Fault);
  read(100); read(100,false); read(100); read(80);
  assert(w.state == Fault);
  read(100); read(100);
  assert(w.state == Normal);
  c.clean = 0;
  read(100);
  assert(!w.valid);
  c = {0,200,-1,200,100,10,30,0.5,2};
  read(100); read(180);
  assert(w.filtered == 60);
  read(180);
  assert(w.state == Fault);
  read(200);
  assert(!w.valid && w.state == Fault && isnan(w.filtered));
  read(100);
  assert(w.state == Fault);
  read(100);
  assert(w.state == Normal && w.valid);
  c.direction = 0;
  read(100);
  assert(!w.valid);
  c.direction = -1;
  c.recover = c.dirty;
  read(100);
  assert(!w.valid);
  wire("EQ-01"); wire("EQ-02");
}

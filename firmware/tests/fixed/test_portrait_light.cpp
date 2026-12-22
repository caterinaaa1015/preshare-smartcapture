// From tests/fixed: cl /std:c++17 /utf-8 /EHsc /I. test_portrait_light.cpp
#include "Arduino.h"
#include <string>

// Keep the existing pin-level BH1750 mock. Capture complete serial exchanges here.
struct ControlPort {
  std::string input, output;
  void begin(int baud) { assert(baud == 115200); }
  int available() { return int(input.size()); }
  int read() { int c = input.front(); input.erase(0, 1); return c; }
  void print(const char *s) { output += s; }
  void print(int x) { output += std::to_string(x); }
  void print(float x, int decimals) {
    char buf[24];
    snprintf(buf, sizeof buf, "%.*f", decimals, x);
    output += buf;
  }
  template<typename T> void println(T value) { print(value); output += "\n"; }
} port;

#define Serial port
#include "../../portrait_light/portrait_light.ino"
#undef Serial

void feed(const char *s) {
  port.input += s;
  port.output.clear();
  readControls();
  assert(port.input.empty());
  if (*s == 'P') assert(port.output.empty());
}
void advance(unsigned long ms) {
  unsigned long start = millis();
  while (millis() - start < ms) loop();
}
void sample() {
  port.output.clear();
  int n = chip.reads;
  for (int i = 0; i < 400 && chip.reads == n; ++i) loop();
  assert(chip.reads == n + 1);
  assert(port.output.size() >= 8 && port.output.substr(port.output.size() - 8) == " cap=40\n");
}
void expect(LightMode mode, int level) {
  assert(lightMode == mode && ledPercent == level && level <= 40);
  assert(pinDuty == (level * 255 + 50) / 100);
}
int main() {
  setup();
  expect(LIGHT_PAUSED, 0);
  feed("P40\n");
  sample();
  assert(port.output == "WARMUP lux=20.0 filtered_lux=20.0 target=40% led_cmd=0% pwm=0 cap=40\n");
  feed("P40\n");
  sample();
  expect(LIGHT_PAUSED, 0);
  assert(port.output.find("PAUSED lux=") == 0);

  feed("P0"); advance(30); expect(LIGHT_PAUSED, 0);
  feed("4\n"); expect(LIGHT_FACE, 0);
  sample(); expect(LIGHT_FACE, 4);
  assert(port.output == "FACE lux=20.0 filtered_lux=20.0 target=4% led_cmd=4% pwm=10 cap=40\n");
  for (int i = 2; i <= 11; ++i) {
    feed("P40\nP40\n");  // Multiple updates cannot speed up the ramp.
    sample();
    expect(LIGHT_FACE, i < 10 ? 4 * i : 40);
  }
  feed("P07\n"); expect(LIGHT_FACE, 7);
  feed("P00\n"); expect(LIGHT_FACE, 0);
  sample(); expect(LIGHT_FACE, 0);
  assert(port.output == "FACE lux=20.0 filtered_lux=20.0 target=0% led_cmd=0% pwm=0 cap=40\n");
  feed("0"); expect(LIGHT_PAUSED, 0);
  assert(port.output == "PAUSED led_cmd=0% pwm=0 | send A to resume\n");

  for (auto bad : {"P41\n", "P99\n", "P1\n", "P100\n", "P10A\n", "P1A\n",
                   "P-1\n", "P05\r\n", "P\n", "PxxA\n"}) {
    feed("P18\n"); sample(); expect(LIGHT_FACE, 4);
    feed(bad); expect(LIGHT_PAUSED, 0);
  }
  feed("P40"); advance(260); feed("\n"); expect(LIGHT_PAUSED, 0);
  feed("P20\n"); advance(1500); expect(LIGHT_FACE, 20);
  feed("P20\n"); advance(1500); expect(LIGHT_FACE, 20);
  simulatedMs = lastFace + 1799; checkTimeouts(); expect(LIGHT_FACE, 20);
  simulatedMs += 1; checkTimeouts(); expect(LIGHT_PAUSED, 0);
  advance(1000); expect(LIGHT_PAUSED, 0);

  feed("A"); sample(); expect(LIGHT_AMBIENT, 4);
  advance(3500); expect(LIGHT_AMBIENT, 40);
  chip.raw = 1200;
  sample(); expect(LIGHT_AMBIENT, 36);
  advance(5000); expect(LIGHT_AMBIENT, 0);
  feed("P36\n"); sample(); expect(LIGHT_FACE, 4);
  feed("0"); expect(LIGHT_PAUSED, 0);

  chip.raw = 24;
  feed("A"); advance(3000); expect(LIGHT_AMBIENT, 40);
  chip.fault = READ_NACK;
  advance(400); expect(LIGHT_PAUSED, 0);
  chip.fault = OK;
  advance(2200); expect(LIGHT_PAUSED, 0);

  for (auto fault : {NO_ACK, MODE_NACK, READ_NACK, SDA_LOW, SCL_LOW, FINAL_NACK_LOW}) {
    feed("P20\n"); sample(); expect(LIGHT_FACE, 4);
    chip.fault = fault;
    advance(400); expect(LIGHT_PAUSED, 0);
    assert(goodSamples == 0 && port.output.find("BH1750 ERROR:") != std::string::npos);
    feed("P30\n"); feed("A");
    chip.fault = OK;
    advance(2200); expect(LIGHT_PAUSED, 0);
  }
  feed("P20\n"); sample(); expect(LIGHT_FACE, 4);
  simulatedMs += 1200; loop(); expect(LIGHT_PAUSED, 0);
  advance(2200); expect(LIGHT_PAUSED, 0);
  simulatedMs = 0xffffff00UL; lastGood = millis();
  feed("P40\n"); expect(LIGHT_FACE, 0);
  simulatedMs += 1750; lastGood = millis(); feed("P12");
  simulatedMs += 50; checkTimeouts(); expect(LIGHT_PAUSED, 0);
  feed("\n"); expect(LIGHT_PAUSED, 0);
  puts("PASS: startup, warmup, framed FACE, 40% cap, PWM, watchdog, standalone A, faults and clock wrap");
}

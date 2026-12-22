// From tests/fixed: cl /std:c++17 /utf-8 /I. test_auto_light_fixed.cpp
#include "../../auto_light_fixed/auto_light_fixed.ino"

void advance(unsigned long ms) {
  unsigned long start = millis();
  while (millis() - start < ms) loop();
}
void expectLight(int percent) {
  assert(ledPercent == percent && pinDuty == (percent * 255 + 50) / 100);
}
int main() {
  setup();
  expectLight(0);
  advance(600);
  assert(chip.reads == 1);
  expectLight(0);
  advance(250);
  expectLight(8);
  advance(4000);
  expectLight(100);
  Serial.key = '0'; loop(); advance(600); expectLight(0);
  Serial.key = 'A'; loop();
  chip.raw = 330; advance(6000); expectLight(50);  // 0x014A gives 275 lux.
  chip.raw = 1200; advance(5000); expectLight(0);
  chip.raw = 0; advance(6000); expectLight(100);  // Valid zero with ACKs.
  const Fault faults[] = { NO_ACK, READ_NACK, SDA_LOW, SCL_LOW, FINAL_NACK_LOW };
  for (Fault fault : faults) {
    chip.fault = fault;
    advance(350);
    expectLight(0);
    assert(goodSamples == 0);
    chip.fault = MODE_NACK;
    advance(1500);  // A failed mode command must prevent recovery.
    expectLight(0);
    assert(goodSamples == 0);
    chip.fault = OK;
    advance(6000);
    expectLight(100);
  }
  simulatedMs += 1500;
  loop();
  expectLight(0);
  assert(goodSamples == 0);
  puts("PASS: simulated BH1750 commands, bytes, ACK/NACK, stuck lines, PWM, pause, retry and stale data");
}

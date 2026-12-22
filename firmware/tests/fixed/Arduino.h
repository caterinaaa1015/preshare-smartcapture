#pragma once
#include "../Arduino.h"  // Shared host clock, serial port and PWM assertions.

constexpr int LOW = 0, OUTPUT = 2, INPUT_PULLUP = 3;
unsigned long subMs = 0;
void delayMicroseconds(unsigned long us) {
  subMs += us;
  simulatedMs += subMs / 1000;
  subMs %= 1000;
}
unsigned long micros() {
  delayMicroseconds(1);  // Time advances even while waiting for a stuck clock.
  return simulatedMs * 1000 + subMs;
}

// Emulate a BH1750 on D12/D13. Count SCL falling edges between START and STOP.
enum Fault { OK, NO_ACK, MODE_NACK, READ_NACK, SDA_LOW, SCL_LOW, FINAL_NACK_LOW };
struct {
  Fault fault = OK;
  uint16_t raw = 24;
  bool sda = true, scl = true, active = false;
  int pulse = -1, address = 0, command = 0;
  unsigned long powered = 0, measuring = 0;
  int reads = 0;
} chip;

void digitalWrite(int pin, int value) {
  assert((pin == 12 || pin == 13) && value == LOW);
}
void pinMode(int pin, int mode) {
  assert((pin == 12 || pin == 13) && (mode == INPUT_PULLUP || mode == OUTPUT));
  bool released = mode == INPUT_PULLUP;
  if (pin == 12) {
    if (chip.scl && released != chip.sda) {
      chip.active = !released;
      chip.pulse = -1;
      chip.address = chip.command = 0;
    }
    chip.sda = released;
  } else {
    if (chip.active && chip.scl && !released) {
      int n = chip.pulse++;
      if (n >= 0 && n < 8) chip.address = 2 * chip.address + chip.sda;
      if (n >= 9 && n < 17) chip.command = 2 * chip.command + chip.sda;
    }
    chip.scl = released;
  }
}
int digitalRead(int pin) {
  if (pin == 13) return chip.scl && chip.fault != SCL_LOW;
  assert(pin == 12);
  if (chip.fault == SDA_LOW) return LOW;
  int n = chip.pulse;
  if (!chip.active || n < 8) return chip.sda;
  if (n == 8) {
    assert(chip.sda && (chip.address >> 1) == 0x23);
    return chip.fault == NO_ACK || (chip.fault == READ_NACK && chip.address == 0x47);
  }
  if (chip.address == 0x46) {
    if (n != 17) return chip.sda;
    assert(chip.sda);
    if (chip.command == 1) {
      chip.powered = millis();
      chip.measuring = 0;
    } else {
      assert(chip.command == 0x10 && chip.powered && millis() - chip.powered >= 5);
      if (chip.fault == MODE_NACK) return 1;
      chip.measuring = millis();
    }
    return LOW;
  }
  assert(chip.measuring && millis() - chip.measuring >= 230);
  if (n == 17) { assert(!chip.sda); return LOW; }  // Master ACK of first byte.
  assert(chip.sda && n <= 26);
  if (n == 26) { ++chip.reads; return chip.fault != FINAL_NACK_LOW; }
  int bit = n < 17 ? 15 - (n - 9) : 7 - (n - 18);
  return (chip.raw >> bit) & 1;
}

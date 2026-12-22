// Host-only adapter. The Arduino IDE builds only the sibling auto_light directory.
#pragma once
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

unsigned long simulatedMs = 0;
unsigned long millis() { return simulatedMs; }
void delay(unsigned long ms) { simulatedMs += ms; }
int constrain(int x, int low, int high) { return x<low ? low : x>high ? high : x; }
int pinDuty = -1;
void analogWriteResolution(int bits) { assert(bits == 8); }
void analogWritePeriod(int period) { assert(period == 1000); }
void analogWrite(int pin, int value) {
  assert(pin == 7 && value >= 0 && value <= 255);
  pinDuty = value;
}
struct {
  int key = -1;
  void begin(int baud) { assert(baud == 115200); }
  int available() { return key >= 0; }
  int read() { int ch=key; key=-1; return ch; }
  template<typename T> void print(T) {}
  void print(float,int) {}
  template<typename T> void println(T) {}
} Serial;

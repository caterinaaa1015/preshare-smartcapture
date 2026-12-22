#pragma once
#include "Arduino.h"

struct {
  uint16_t sample = 0;
  int failCommand = -1, cmd = -1, remaining = 0;
  bool shortRead = false;
  unsigned long measuringSince = 0;
  void begin() {}
  void setClock(int hz) { assert(hz==100000); }
  void beginTransmission(int address) { assert(address==0x23); }
  void write(int code) {
    assert(code==0x20 || code==0);
    cmd=code;
    if (code==0x20) measuringSince=millis();
  }
  int endTransmission() { return cmd==failCommand ? 255 : 0; }
  int requestFrom(int address,int count) {
    assert(address==0x23 && count==2 && cmd==0x20);
    assert(millis()-measuringSince>=180);
    remaining=shortRead ? 1 : 2;
    return remaining;
  }
  int available() { return remaining; }
  int read() { assert(remaining>0); return --remaining ? sample>>8 : sample&255; }
} Wire;

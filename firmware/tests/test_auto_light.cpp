// Build with a host C++ compiler, e.g. cl /std:c++17 /utf-8 /I. test_auto_light.cpp
#include "../auto_light/auto_light.ino"

void advance(unsigned long ms) {
  unsigned long start=millis();
  do { loop(); } while(millis()-start < ms);
}
void expectLight(int expected) {
  fprintf(stderr,"Simulated t=%lu ms: %d%% PWM=%d, expected %d%%\n", millis(), ledPercent, pinDuty,expected);
  assert(ledPercent==expected && pinDuty==(expected*255+50)/100);
}
int main() {
  assert(targetForLux(0)==100 && targetForLux(50)==100);
  assert(targetForLux(275)==50 && targetForLux(500)==0 && targetForLux(10000)==0);
  for (int i=1; i<=1000; ++i) assert(targetForLux(i)<=targetForLux(i-1));
  setup();
  expectLight(0);
  Wire.sample = 0;
  advance(600);
  expectLight(0); // first good sample stays off
  advance(200);
  expectLight(8);
  advance(4000);
  expectLight(100);
  Serial.key='0'; loop(); expectLight(0);
  advance(1000); expectLight(0);
  Serial.key='A'; loop();
  Wire.sample = 330; // 275 lux, high byte must be counted
  advance(6000); expectLight(50);
  adjustLed(51); adjustLed(51); expectLight(50);
  adjustLed(49); adjustLed(51); expectLight(50);
  adjustLed(51); adjustLed(51); expectLight(51);
  Wire.sample = 1200;
  advance(4000); expectLight(0);
  Wire.sample = 24;
  advance(6000); expectLight(100);
  Wire.failCommand = 0x20; advance(500); expectLight(0);
  Wire.failCommand = -1; advance(6000); expectLight(100);
  Wire.failCommand = 0; advance(500); expectLight(0);
  Wire.failCommand = -1; advance(6000); expectLight(100);
  Wire.shortRead=true; advance(500); expectLight(0);
  Wire.shortRead=false; advance(6000); expectLight(100);
  simulatedMs += 1500; loop(); expectLight(0);
  simulatedMs = 0xfffffe00UL; sensorFault("wrap");
  advance(6000); expectLight(100);
  puts("PASS: thresholds, fade, I2C timing and faults, retry, pause, stale data, clock wrap");
}

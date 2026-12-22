/*
  AMB82 MINI + GY-302 only. Unplug the 12 V supply. Serial 115200.
  VDD33 -> VCC, GND -> GND, 12 -> SDA, 13 -> SCL. Leave ADDR open.
  Check the ACK bits directly. The installed AmebaPro2 Wire.requestFrom()
  reports the requested length even when the underlying read fails.
  Only test the two possible BH1750 addresses. Never enable the lamp.
*/
#include <Arduino.h>

constexpr uint8_t DATA_PIN = 12, CLOCK_PIN = 13, LAMP_PIN = 7;
constexpr uint8_t POWER_ON = 0x01, CONTINUOUS_HIGH_RES = 0x10;
constexpr uint8_t ADDRESSES[] = {0x23, 0x5C};

class SensorBus {
  uint8_t data, clock;
  // Open drain: only drive LOW. On this core INPUT would enable a pull-down.
  static void releaseLine(uint8_t pin) { pinMode(pin, INPUT_PULLUP); }
  static void low(uint8_t pin) {
    digitalWrite(pin, LOW);
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  static void settle() { delayMicroseconds(15); }
  bool raiseClock() {
    releaseLine(clock);
    const unsigned long start = micros();
    while (!digitalRead(clock)) {
      if (micros() - start >= 2500) { fault = true; return false; }
    }
    settle();
    return true;
  }
  bool start() {
    releaseLine(data);
    if (!raiseClock() || !digitalRead(data)) { fault = true; return false; }
    low(data);
    settle();
    low(clock);
    return true;
  }
  bool stop(bool ok) {
    low(clock);
    low(data);
    settle();
    raiseClock();
    releaseLine(data);
    settle();
    if (!digitalRead(data) || !digitalRead(clock)) fault = true;
    return ok && !fault;
  }
  // One clock pulse. A released data line is sampled for both reads and ACK.
  bool pulse(bool releaseData, bool &sample) {
    if (releaseData) releaseLine(data); else low(data);
    settle();
    if (!raiseClock()) return false;
    sample = digitalRead(data) != LOW;
    low(clock);
    settle();
    return true;
  }
  bool sendByte(uint8_t value) {
    bool bit;
    for (uint8_t mask = 0x80; mask; mask >>= 1) {
      if (!pulse(value & mask, bit)) return false;
      if ((value & mask) && !bit) { fault = true; return false; }
    }
    return pulse(true, bit) && !bit;
  }
  bool getByte(uint8_t &value, bool last) {
    bool bit;
    value = 0;
    for (int i = 0; i < 8; ++i) {
      if (!pulse(true, bit)) return false;
      value = (value << 1) | bit;
    }
    return pulse(last, bit);  // ACK first byte, NACK last byte.
  }
public:
  bool fault = false;
  SensorBus(uint8_t sda, uint8_t scl) : data(sda), clock(scl) {}
  bool command(uint8_t address, uint8_t cmd) {
    if (!start()) return false;
    return stop(sendByte(address << 1) && sendByte(cmd));
  }
  bool readLux(uint8_t address, uint16_t &raw) {
    uint8_t hi = 0, lo = 0;
    if (!start()) return false;
    if (!stop(sendByte((address << 1) | 1) && getByte(hi, false) && getByte(lo, true))) return false;
    raw = (uint16_t(hi) << 8) | lo;
    return true;
  }
};

void setup() {
  pinMode(LAMP_PIN, OUTPUT);
  digitalWrite(LAMP_PIN, LOW);
  pinMode(DATA_PIN, INPUT_PULLUP);
  pinMode(CLOCK_PIN, INPUT_PULLUP);
  Serial.begin(115200);
  delay(500);
  Serial.println("BH1750_CHECK | lamp OFF | USB only");
}

void loop() {
  Serial.print("BH1750_CHECK ");
  const int d12 = digitalRead(DATA_PIN), d13 = digitalRead(CLOCK_PIN);
  if (!d12 || !d13) {
    Serial.print("BUS_LOW D12="); Serial.print(d12);
    Serial.print(" D13="); Serial.println(d13);
    delay(1000);
    return;
  }
  // Try the opposite signal order only if the normal pair did not answer.
  for (int reversed = 0; reversed <= 1; ++reversed) {
    SensorBus bus(reversed ? CLOCK_PIN : DATA_PIN, reversed ? DATA_PIN : CLOCK_PIN);
    for (uint8_t addr : ADDRESSES) {
      if (!bus.command(addr, POWER_ON)) {
        if (!bus.fault) continue;
        Serial.println("BUS_ERROR");
        delay(1000);
        return;
      }
      Serial.print(reversed ? "SDA=13 SCL=12 " : "SDA=12 SCL=13 ");
      Serial.print(addr == 0x23 ? "addr=0x23 " : "addr=0x5C ");
      delay(5);
      const bool measuring = bus.command(addr, CONTINUOUS_HIGH_RES);
      delay(230);  // First result at default sensitivity takes up to 180 ms.
      uint16_t raw = 0;
      if (!measuring || !bus.readLux(addr, raw)) {
        Serial.println(bus.fault ? "BUS_ERROR" : "READ_ERROR");
      } else {
        if (reversed) Serial.print("SWAPPED ");
        Serial.print(raw == 0 ? "ZERO" : (raw == 65535 ? "FULL_SCALE" : "DATA"));
        Serial.print(" raw="); Serial.print(raw);
        Serial.print(" lux="); Serial.println(raw / 1.2f, 1);
      }
      delay(600);
      return;
    }
  }
  Serial.println("NO_ACK 0x23/0x5C both orders");
  delay(1000);
}

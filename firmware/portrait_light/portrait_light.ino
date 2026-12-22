/*
  PreShare 人像補光 | AMB82 MINI + GY-302 + 高電位觸發的 D7 PWM 模組
  115200 baud。開機暫停，0 暫停，A 依照度補光，Pnn 加 LF 進入人像控制。
  人像模式需持續收到完整命令。LED 百分比與 PWM 都是控制指令。
*/
#include <Arduino.h>

constexpr float DARK_LUX = 50.0f, BRIGHT_LUX = 500.0f;
constexpr float SMOOTHING = 0.35f;
constexpr int MAX_LED_PERCENT = 40;
constexpr int STEP_PERCENT = 4;
constexpr uint8_t BH1750_ADDR = 0x23, LED_PIN = 7;
constexpr unsigned long FACE_TIMEOUT_MS = 1800, PACKET_TIMEOUT_MS = 250;
constexpr uint8_t DATA_PIN = 12, CLOCK_PIN = 13;
constexpr uint8_t POWER_ON = 0x01, CONTINUOUS_HIGH_RES = 0x10;
constexpr unsigned long CONVERSION_MS = 230; // BH1750 高解析度預設最長 180 ms
constexpr unsigned long PERIOD_MS = 250;
constexpr unsigned long RETRY_MS = 1000;
constexpr unsigned long STALE_MS = 1200;

// 與 bh1750_check 採用同一讀法，避開 Wire.requestFrom() 固定回報要求長度的問題。
// 只在收到位址、命令和讀取回應後才使用感測值。沒有回應時不會當成 0 lux。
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
      value = uint8_t((value << 1) | uint8_t(bit));
    }
    // The sensor must release SDA when we NACK the last byte.
    return pulse(last, bit) && (!last || bit);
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

enum LightMode { LIGHT_PAUSED, LIGHT_AMBIENT, LIGHT_FACE };
enum PacketState { IDLE_INPUT, TENS_DIGIT, ONES_DIGIT, WAIT_LF, DISCARD_INPUT };
LightMode lightMode = LIGHT_PAUSED;
PacketState packet = IDLE_INPUT;
unsigned long packetStart = 0, lastFace = 0;
int packetValue = 0, faceTarget = 0;
int ledPercent = 0, pwmValue = 0;
bool measuring = false;
uint8_t goodSamples = 0;
float filteredLux = 0;
unsigned long startedAt = 0, nextStart = 0, lastGood = 0;

void writeLed(int percent) {
  ledPercent = constrain(percent, 0, MAX_LED_PERCENT);
  const int duty = (ledPercent * 255 + 50) / 100;
  if (duty != pwmValue) {
    pwmValue = duty;
    analogWrite(LED_PIN, pwmValue);
  }
}

void pauseLight() {
  lightMode = LIGHT_PAUSED;
  faceTarget = 0;
  writeLed(0);
}

void sensorFault(const char *reason) {
  pauseLight();
  packet = IDLE_INPUT;
  goodSamples = 0;
  measuring = false;
  nextStart = millis() + RETRY_MS;
  Serial.print("BH1750 ERROR: ");
  Serial.println(reason);
}

void checkTimeouts() {
  const unsigned long now = millis();
  if (packet != IDLE_INPUT && now - packetStart >= PACKET_TIMEOUT_MS) {
    packet = IDLE_INPUT;
    pauseLight();
  }
  if (lightMode == LIGHT_FACE && now - lastFace >= FACE_TIMEOUT_MS) {
    pauseLight();
    // An unfinished command must not survive expiration of the previous one.
    if (packet != IDLE_INPUT) packet = DISCARD_INPUT;
  }
}

bool healthy() {
  return goodSamples >= 2 && millis() - lastGood < STALE_MS;
}

void readControls() {
  // Bound work per loop so a noisy serial connection cannot starve the watchdog.
  for (int n = 0; n < 32 && Serial.available() > 0; ++n) {
    checkTimeouts();
    const int key = Serial.read();
    if (packet == IDLE_INPUT) {
      if (key == '0') {
        pauseLight();
        Serial.println("PAUSED led_cmd=0% pwm=0 | send A to resume");
      } else if (key == 'A') {
        if (healthy()) {
          lightMode = LIGHT_AMBIENT;
          faceTarget = 0;
          Serial.println("AUTO enabled");
        }
      } else if (key == 'P') {
        packet = TENS_DIGIT;
        packetStart = millis();
      } else if (key != '\r' && key != '\n') {
        pauseLight();
        packet = DISCARD_INPUT;
        packetStart = millis();
      }
    } else if (packet == DISCARD_INPUT) {
      if (key == '\n') packet = IDLE_INPUT;
    } else if (packet == TENS_DIGIT && key >= '0' && key <= '4') {
      packetValue = (key - '0') * 10;
      packet = ONES_DIGIT;
    } else if (packet == ONES_DIGIT && key >= '0' && key <= '9'
               && packetValue + key - '0' <= MAX_LED_PERCENT) {
      packetValue += key - '0';
      packet = WAIT_LF;
    } else if (packet == WAIT_LF && key == '\n') {
      packet = IDLE_INPUT;
      if (healthy()) {
        lightMode = LIGHT_FACE;
        lastFace = millis();
        faceTarget = packetValue;
        if (faceTarget < ledPercent) writeLed(faceTarget);
      } else {
        pauseLight();
      }
    } else {
      // Reject the whole malformed frame, including a possible embedded A.
      pauseLight();
      packet = key == '\n' ? IDLE_INPUT : DISCARD_INPUT;
    }
  }
}

int targetForLux(float lux) {
  if (lux <= DARK_LUX) return MAX_LED_PERCENT;
  if (lux >= BRIGHT_LUX) return 0;
  return int((BRIGHT_LUX - lux) / (BRIGHT_LUX - DARK_LUX) * MAX_LED_PERCENT + 0.5f);
}

void processSample(uint16_t raw) {
  const float lux = raw / 1.2f;
  if (!goodSamples) filteredLux = lux;
  else filteredLux += SMOOTHING * (lux - filteredLux);
  if (goodSamples < 2) ++goodSamples;
  lastGood = millis();

  const int target = lightMode == LIGHT_FACE ? faceTarget : targetForLux(filteredLux);
  if (lightMode == LIGHT_PAUSED || goodSamples < 2) {
    writeLed(0);
  } else {
    const int lower = lightMode == LIGHT_FACE ? -MAX_LED_PERCENT : -STEP_PERCENT;
    writeLed(ledPercent + constrain(target - ledPercent, lower, STEP_PERCENT));
  }

  const char *state = goodSamples < 2 ? "WARMUP" : lightMode == LIGHT_PAUSED ? "PAUSED"
                          : lightMode == LIGHT_FACE ? "FACE" : "AUTO";
  Serial.print(state);
  Serial.print(" lux="); Serial.print(lux, 1);
  Serial.print(" filtered_lux="); Serial.print(filteredLux, 1);
  Serial.print(" target="); Serial.print(target);
  Serial.print("% led_cmd="); Serial.print(ledPercent);
  Serial.print("% pwm="); Serial.print(pwmValue);
  Serial.print(" cap="); Serial.println(MAX_LED_PERCENT);
}

void setup() {
  analogWriteResolution(8);
  analogWritePeriod(1000);  // AMB82 MINI: 1000 us = 1 kHz
  analogWrite(LED_PIN, 0);
  Serial.begin(115200);
  pinMode(DATA_PIN, INPUT_PULLUP);
  pinMode(CLOCK_PIN, INPUT_PULLUP);
  nextStart = millis() + 300;
  Serial.println("PreShare PORTRAIT_LIGHT | BH1750 SDA=12 SCL=13 | PWM=7 | 0=OFF A=AUTO Pnn=FACE");
}

void loop() {
  checkTimeouts();
  readControls();
  const unsigned long now = millis();
  if (goodSamples && now - lastGood >= STALE_MS) {
    sensorFault("stale sample");
  } else if (!measuring) {
    if ((int32_t)(now - nextStart) >= 0) {
      SensorBus bus(DATA_PIN, CLOCK_PIN);
      if (!bus.command(BH1750_ADDR, POWER_ON)) {
        sensorFault(bus.fault ? "bus low or timeout" : "no ACK on power on");
      } else {
        delay(5);
        if (!bus.command(BH1750_ADDR, CONTINUOUS_HIGH_RES)) {
          sensorFault(bus.fault ? "bus error" : "no ACK on measurement");
        } else {
          startedAt = millis();
          nextStart = now + PERIOD_MS;
          measuring = true;
        }
      }
    }
  } else if (now - startedAt >= CONVERSION_MS) {
    measuring = false;
    SensorBus bus(DATA_PIN, CLOCK_PIN);
    uint16_t raw = 0;
    if (!bus.readLux(BH1750_ADDR, raw)) {
      sensorFault(bus.fault ? "bus low or timeout" : "read failed");
    } else {
      checkTimeouts();
      processSample(raw);
    }
  }
  delay(5); // 量測等待期間仍可讀取序列埠的關燈指令
}

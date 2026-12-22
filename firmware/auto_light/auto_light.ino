/*
  PreShare 自動補光 | Realtek AMB82 MINI + GY-302 (BH1750) + XY-MOS
  Wire: SDA -> 12, SCL -> 13, VCC -> 3.3V, GND -> GND, ADDR 留空。
  D7 -> TRIG/PWM，板子 GND -> 模組 GND。僅適用 3.3V 高電位觸發模組。
  12V 只接 MOS 的 VIN 電源端，燈條接 OUT 端。改線前拔掉 USB 和 12V。
  序列埠 115200，送 0 暫停關燈，送 A 恢復自動。重新上電預設自動。
  第一輪僅插 USB。led_cmd 是控制指令，不是實測亮度。
*/
#include <Arduino.h>
#include <Wire.h>

// ---- 現場可調整的參數 ----
constexpr float DARK_LUX = 50.0f;      // 感測照度低於或等於此值，目標最亮
constexpr float BRIGHT_LUX = 500.0f;   // 高於或等於此值，目標關燈
constexpr int MAX_LED_PERCENT = 100;   // 初次接實燈可改為 30，確認後再提高
constexpr uint8_t BH1750_ADDR = 0x23;  // GY-302 ADDR 留空通常為 0x23
constexpr uint8_t LED_PIN = 7;
constexpr int STEP_PERCENT = 8;         // 每個量測週期最多改變 8 個百分點
constexpr int DEADBAND = 2;             // 小於 2 個百分點的變化，連續 3 次才跟進
constexpr float SMOOTHING = 0.35f;     // 0~1，越高反應越快

static_assert(DARK_LUX >= 0 && DARK_LUX < BRIGHT_LUX, "Check lux limits");
static_assert(MAX_LED_PERCENT >= 1 && MAX_LED_PERCENT <= 100, "Check LED limit");
static_assert(STEP_PERCENT > 0 && STEP_PERCENT <= 100, "Check ramp step");
static_assert(SMOOTHING > 0 && SMOOTHING <= 1, "Check smoothing");

constexpr uint8_t ONE_TIME_HIGH_RES = 0x20;
constexpr uint8_t POWER_DOWN = 0x00;
constexpr unsigned long CONVERSION_MS = 200; // BH1750 高解析度預設最長 180 ms
constexpr unsigned long PERIOD_MS = 250;
constexpr unsigned long RETRY_MS = 1000;
constexpr unsigned long STALE_MS = 1200;

bool paused = false;
bool measuring = false;
uint8_t goodSamples = 0;
float filteredLux = 0;
int ledPercent = 0;
int pwmValue = 0;
int smallTarget = -1;
uint8_t smallCount = 0;
unsigned long startedAt = 0;
unsigned long nextStart = 0;
unsigned long lastGood = 0;

void writeLed(int percent) {
  smallCount = 0;
  ledPercent = constrain(percent, 0, MAX_LED_PERCENT);
  const int duty = (ledPercent * 255 + 50) / 100;
  if (duty != pwmValue) {
    pwmValue = duty;
    analogWrite(LED_PIN, pwmValue);
  }
}

int targetForLux(float lux) {
  if (lux <= DARK_LUX) return MAX_LED_PERCENT;
  if (lux >= BRIGHT_LUX) return 0;
  const float fraction = (BRIGHT_LUX - lux) / (BRIGHT_LUX - DARK_LUX);
  return (int)(fraction * MAX_LED_PERCENT + 0.5f);
}

void adjustLed(int target) {
  if (paused || goodSamples < 2) {
    writeLed(0);
    return;
  }
  const int difference = target - ledPercent;
  // 端點一定能到 0 或上限，避免殘光。
  if (difference != 0 && target > 0 && target < MAX_LED_PERCENT && abs(difference) < DEADBAND) {
    if (target != smallTarget) {
      smallTarget = target;
      smallCount = 0;
    }
    if (++smallCount < 3) return;
  }
  writeLed(ledPercent + constrain(difference, -STEP_PERCENT, STEP_PERCENT));
}

bool sendCommand(uint8_t command) {
  Wire.beginTransmission(BH1750_ADDR);
  Wire.write(command);
  return Wire.endTransmission() == 0;
}

void sensorFault(const char *reason) {
  writeLed(0);
  goodSamples = 0;
  measuring = false;
  nextStart = millis() + RETRY_MS;
  Serial.print("BH1750 ERROR: ");
  Serial.print(reason);
  Serial.println(" | led_cmd=0% pwm=0 | check VCC=3.3V GND SDA=12 SCL=13 ADDR; retry");
}

void readControls() {
  while (Serial.available() > 0) {
    const int key = Serial.read();
    if (key == '0') {
      paused = true;
      writeLed(0);
      Serial.println("PAUSED led_cmd=0% pwm=0 | send A to resume");
    } else if (key == 'A' || key == 'a') {
      paused = false;
      Serial.println("AUTO enabled");
    }
  }
}

void processSample(uint16_t raw) {
  const float lux = raw / 1.2f;  // 預設 MTreg=69，單次高解析度模式
  if (goodSamples == 0) filteredLux = lux;
  else filteredLux += SMOOTHING * (lux - filteredLux);
  if (goodSamples < 2) ++goodSamples;
  lastGood = millis();

  const int target = targetForLux(filteredLux);
  adjustLed(target);

  Serial.print(paused ? "PAUSED" : (goodSamples < 2 ? "WARMUP" : "AUTO"));
  Serial.print(" lux="); Serial.print(lux, 1);
  Serial.print(" filtered_lux="); Serial.print(filteredLux, 1);
  Serial.print(" target="); Serial.print(target);
  Serial.print("% led_cmd="); Serial.print(ledPercent);
  Serial.print("% pwm="); Serial.println(pwmValue);
}

void setup() {
  analogWriteResolution(8);
  analogWritePeriod(1000);  // AMB82 MINI: 1000 us = 1 kHz
  analogWrite(LED_PIN, 0);
  Serial.begin(115200);
  Wire.begin();             // AMB82 MINI 預設 Wire，不能套用 UNO 腳位
  Wire.setClock(100000);
  nextStart = millis() + 300;
  Serial.println("PreShare | BH1750 SDA=12 SCL=13 | PWM=7 | 0=OFF A=AUTO");
}

void loop() {
  readControls();
  const unsigned long now = millis();
  if (goodSamples && now - lastGood >= STALE_MS) {
    sensorFault("stale sample");
  } else if (!measuring) {
    if ((int32_t)(now - nextStart) >= 0) {
      if (!sendCommand(ONE_TIME_HIGH_RES)) {
        sensorFault("no ACK on start");
      } else {
        startedAt = millis();
        measuring = true;
      }
    }
  } else if (now - startedAt >= CONVERSION_MS) {
    measuring = false;
    nextStart = startedAt + PERIOD_MS;
    if (Wire.requestFrom((int)BH1750_ADDR, 2) != 2 || Wire.available() < 2) {
      sensorFault("short read");
    } else {
      const int highByteValue = Wire.read();
      const int lowByteValue = Wire.read();
      // AmebaPro2 4.0.9 的 requestFrom 會回傳要求的長度，另外確認感測器有 ACK。
      if (highByteValue < 0 || lowByteValue < 0 || !sendCommand(POWER_DOWN)) {
        sensorFault("read or ACK failed");
      } else {
        processSample((uint16_t)((highByteValue << 8) | lowByteValue));
      }
    }
  }
  delay(5); // 量測等待期間仍可讀取序列埠的關燈指令
}

// Shadow Lap 2.0 - actuator guard for a bench demo (Arduino Uno).
// UNTESTED ON HARDWARE: written as a starting point; check every pin and value before powering a motor.
// Use a small DC motor with nothing attached. Never a blade.
//
// The Uno owns the motor driver. It accepts a speed only inside a signed, numbered, short-lived
// authorisation from the host (tools/serial_bridge.py). Anything else means the motor stays off:
//   * enable pin has a hardware 10k pull-down: if this board resets or hangs, the driver is disabled;
//   * each authorisation is valid for ttl_ms after it arrives (software watchdog); the AVR hardware
//     watchdog resets the board if the loop itself hangs;
//   * sequence numbers must increase (replayed / reordered commands are ignored);
//   * the STOP button (pin 2 to GND) latches the motor off until RESET_STOP is sent while the button
//     is released AND the motor is off; the host cannot override a pressed button;
//   * after power-up the guard is unpaired: it ignores commands until PAIR,<session> arrives.
//
// Wire format, one line each (ASCII, 115200 baud):
//   PAIR,<session>
//   A,<session>,<seq>,<ttl_ms>,<speed_mm_s>,<hmac_hex>
//   RESET_STOP
// hmac_hex = HMAC-SHA256(key, "<session>|<seq>|<ttl_ms>|<speed_mm_s>") in lowercase hex.
// Library: "Crypto" by Rhys Weatherley (Arduino Library Manager, free).

#include <avr/wdt.h>
#include <SHA256.h>

const uint8_t PIN_ENABLE = 9;      // PWM to driver EN (TB6612 PWMA or L298N ENA), 10k pull-down to GND
const uint8_t PIN_DIR = 8;         // fixed forward direction
const uint8_t PIN_STOP = 2;        // STOP button to GND, internal pull-up
const uint8_t PIN_BLADE = 10;      // blade enable: HIGH only while motion is authorised. On the bench wire an LED
                                   // (with a 220 ohm resistor), never a blade. 10k pull-down to GND keeps it off.
const uint16_t V_CAP_MM_S = 800;   // hard cap, same as the mower profile's 0.8 m/s
const uint16_t TTL_MAX_MS = 200;   // never trust an authorisation for longer than this
const char KEY[] = "change-this-pairing-key";

char session[17] = "";
bool paired = false;
unsigned long lastSeq = 0;
unsigned long expiresAt = 0;
uint16_t speedMmS = 0;
volatile bool stopLatched = false;

void onStop() { stopLatched = true; }

void motorOff() { analogWrite(PIN_ENABLE, 0); digitalWrite(PIN_BLADE, LOW); }

void setup() {
  pinMode(PIN_ENABLE, OUTPUT);
  motorOff();
  pinMode(PIN_BLADE, OUTPUT);
  digitalWrite(PIN_BLADE, LOW);
  pinMode(PIN_DIR, OUTPUT);
  digitalWrite(PIN_DIR, HIGH);
  pinMode(PIN_STOP, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_STOP), onStop, FALLING);
  if (digitalRead(PIN_STOP) == LOW) stopLatched = true;
  Serial.begin(115200);
  wdt_enable(WDTO_250MS);
  Serial.println(F("GUARD,boot,unpaired"));
}

bool macOk(const char* body, const char* macHex) {
  SHA256 h;
  uint8_t out[32];
  h.resetHMAC(KEY, strlen(KEY));
  h.update(body, strlen(body));
  h.finalizeHMAC(KEY, strlen(KEY), out, sizeof(out));
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + 2 * i, "%02x", out[i]);
  return strncmp(hex, macHex, 64) == 0;
}

void handle(char* line) {
  if (strncmp(line, "PAIR,", 5) == 0) {
    if (speedMmS > 0 && millis() < expiresAt) { Serial.println(F("GUARD,reject,pair_while_moving")); return; }
    strncpy(session, line + 5, 16); session[16] = 0;
    paired = true; lastSeq = 0; expiresAt = 0; speedMmS = 0;
    Serial.println(F("GUARD,paired"));
    return;
  }
  if (strcmp(line, "RESET_STOP") == 0) {
    if (digitalRead(PIN_STOP) == HIGH && speedMmS == 0) { stopLatched = false; Serial.println(F("GUARD,stop_reset")); }
    else Serial.println(F("GUARD,reject,stop_still_pressed_or_moving"));
    return;
  }
  if (line[0] != 'A' || line[1] != ',') { Serial.println(F("GUARD,reject,unsigned")); return; }
  char* f[6]; int n = 0;
  char* p = strtok(line + 2, ",");
  while (p && n < 6) { f[n++] = p; p = strtok(NULL, ","); }
  if (n != 5 + 0 && n != 5) { /* fallthrough check below */ }
  if (n < 5) { Serial.println(F("GUARD,reject,malformed")); return; }
  const char* ses = f[0]; unsigned long seq = strtoul(f[1], NULL, 10);
  unsigned long ttl = strtoul(f[2], NULL, 10); long spd = atol(f[3]); const char* mac = f[4];
  char body[64];
  snprintf(body, sizeof(body), "%s|%lu|%lu|%ld", ses, seq, ttl, spd);
  if (!macOk(body, mac)) { Serial.println(F("GUARD,reject,bad_signature")); return; }
  if (!paired || strcmp(ses, session) != 0) { Serial.println(F("GUARD,reject,wrong_session")); return; }
  if (seq <= lastSeq) { Serial.println(F("GUARD,reject,replayed_or_reordered")); return; }
  if (spd < 0) { Serial.println(F("GUARD,reject,invalid_speed")); return; }
  lastSeq = seq;
  if (stopLatched) { Serial.println(F("GUARD,reject,stop_latched")); return; }
  speedMmS = (uint16_t) min((long) V_CAP_MM_S, spd);
  expiresAt = millis() + min(ttl, (unsigned long) TTL_MAX_MS);
}

char buf[160]; uint8_t len = 0;

void loop() {
  wdt_reset();
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { buf[len] = 0; handle(buf); len = 0; }
    else if (len < sizeof(buf) - 1) buf[len++] = c;
    else len = 0;                                   // overlong line: drop it
  }
  bool ok = paired && !stopLatched && millis() < expiresAt;
  if (ok) {
    analogWrite(PIN_ENABLE, map(speedMmS, 0, V_CAP_MM_S, 0, 255));
    digitalWrite(PIN_BLADE, speedMmS > 0 ? HIGH : LOW);   // same rule as ActuatorGuard.blade_enabled
  } else { motorOff(); if (millis() >= expiresAt) speedMmS = 0; }
}

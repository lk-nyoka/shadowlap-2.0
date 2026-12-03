// Shadow Lap 2.0 - log a real range sensor for 10 minutes (Arduino Uno + HC-SR04 ultrasonic).
// Prints "t_ms,range_mm" at 20 Hz. Capture with: python tools/capture_log.py COM3 out.csv
// Move your hand or a box towards the sensor, cover it, unplug the echo wire for a moment: that gives
// real noise, real dropouts and a real "stuck" reading to replay through the gate.
const uint8_t TRIG = 7, ECHO = 6;
void setup() { pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT); Serial.begin(115200); Serial.println("t_ms,range_mm"); }
void loop() {
  unsigned long t = millis();
  digitalWrite(TRIG, LOW); delayMicroseconds(2); digitalWrite(TRIG, HIGH); delayMicroseconds(10); digitalWrite(TRIG, LOW);
  unsigned long us = pulseIn(ECHO, HIGH, 25000UL);          // 0 = no echo (timeout)
  Serial.print(t); Serial.print(','); if (us) Serial.println(us / 5.83); else Serial.println("");
  while (millis() - t < 50) {}
}

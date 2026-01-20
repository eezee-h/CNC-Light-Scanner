// C58 (CdS LDR) serial reader for CNC Light Scan
// Protocol: Host sends 'R\n' and we reply one line with an integer (0..1023)
// Wiring: 5V — LDR — A0 — 10kΩ — GND, add 0.1uF from A0 to GND (optional)

#include <Arduino.h>

const int PIN_LDR = A0;
const int N_SAMPLES = 32;        // averaging samples per request
const int US_BETWEEN_SAMPLES = 500; // settle time between samples

int readAveraged() {
  long sum = 0;
  for (int i = 0; i < N_SAMPLES; i++) {
    sum += analogRead(PIN_LDR);
    delayMicroseconds(US_BETWEEN_SAMPLES);
  }
  return (int)(sum / N_SAMPLES);
}

void setup() {
  Serial.begin(115200);
  // If your board is 3.3V or you want better stability, consider
  // using analogReference(INTERNAL) or EXTERNAL with proper voltage.
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'R') {
      int val = readAveraged();
      Serial.println(val);
    }
  }
}


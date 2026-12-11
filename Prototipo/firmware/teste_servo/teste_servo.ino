// Teste do servo SG90 no GPIO4 (PWM 50 Hz): vai a 0 graus, a 90 e volta, e repete a cada 4 s.
// Nao faz parte do protótipo final.
const int PINO = 4;
const int FREQ = 50, BITS = 14;
void servo(int graus) {                       // 500 us (0 graus) a 2400 us (180 graus)
  int us = 500 + (graus * 1900) / 180;
  ledcWrite(PINO, (uint32_t)((uint64_t)us * (1 << BITS) / 20000));
}
void setup() {
  Serial.begin(115200);
  ledcAttach(PINO, FREQ, BITS);
  delay(1000);
  Serial.println("#SERVO teste: 0 -> 90 -> 0 graus a cada 4 s");
}
void loop() {
  Serial.println("0 graus");  servo(0);  delay(2000);
  Serial.println("90 graus"); servo(90); delay(2000);
}

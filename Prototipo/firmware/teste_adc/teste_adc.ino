// Teste do sensor: le o GPIO20 (ADC1) o mais rapido possivel e imprime, a cada 100 ms,
// numero de amostras, minimo, maximo e media. Serve para ver se o buzzer responde a batidas.
// Nao faz parte do protótipo final.
const int PINO = 20;
void setup() {
  Serial.begin(460800);
  analogReadResolution(12);
  analogSetPinAttenuation(PINO, ADC_11db);
  pinMode(PINO, INPUT);
  delay(1000);
  Serial.println("#ADC pino=20 janela=10ms  colunas: t_ms,n,min,max,media");
}
void loop() {
  uint32_t t0 = millis(), n = 0; uint32_t soma = 0; int mn = 4095, mx = 0;
  while (millis() - t0 < 10) {
    int v = analogRead(PINO);
    if (v < mn) mn = v; if (v > mx) mx = v;
    soma += v; n++;
  }
  Serial.printf("%lu,%lu,%d,%d,%.1f\n", (unsigned long)millis(), (unsigned long)n, mn, mx, n ? (double)soma / n : 0.0);
}

// Teste da placa: confirma compilar, gravar e ler a serial. Nao faz parte do protótipo final.
void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("#TESTE placa ok");
  Serial.printf("chip=%s rev=%d nucleos=%d cpu=%d MHz\n", ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores(), ESP.getCpuFreqMHz());
  Serial.printf("heap livre=%u B  PSRAM=%u B  flash=%u B\n", ESP.getFreeHeap(), ESP.getPsramSize(), ESP.getFlashChipSize());
}
void loop() {
  static uint32_t n = 0;
  Serial.printf("vivo %lu\n", (unsigned long)n++);
  delay(1000);
}

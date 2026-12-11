// Atuador da fechadura controlado pelo PC pela serial (provisorio, enquanto o sensor piezo nao chega).
// Comandos de 1 caractere: A = abre (bipe longo, servo abre, volta apos 5 s), N = nega (3 bipes curtos), B = bipe, T = trancar, ? = estado.
const int PINO_SERVO = 4, PINO_BUZ = 20;
int US_TRANCADA = 2400, US_ABERTA = 1500;     // AJUSTAVEL: largura do pulso em cada posicao
const unsigned long ABERTA_MS = 5000;
int alvo_us = US_TRANCADA;
unsigned long prox_pulso = 0, fim_aberta = 0;
// sequencia de bipes: pares (liga_ms, desliga_ms)
int seq_liga[4], seq_desl[4], seq_n = 0, seq_i = 0; unsigned long seq_t = 0; bool buz_on = false;
void bipes(int n, int liga, int desl){ seq_n = n; for(int i=0;i<n;i++){ seq_liga[i]=liga; seq_desl[i]=desl; } seq_i = 0; seq_t = millis(); buz_on = true; digitalWrite(PINO_BUZ, HIGH); }
void setup(){
  Serial.begin(115200);
  pinMode(PINO_SERVO, OUTPUT); digitalWrite(PINO_SERVO, LOW);
  pinMode(PINO_BUZ, OUTPUT); digitalWrite(PINO_BUZ, LOW);
  Serial.println("#ATUADOR pronto");
}
void loop(){
  unsigned long agora = millis();
  while(Serial.available()){
    char c = Serial.read();
    if(c=='P' || c=='C' || c=='O'){                       // P<us>: move agora | C<us>: define trancada | O<us>: define aberta
      long v = Serial.parseInt(); if(v >= 500 && v <= 2500){ if(c=='P') alvo_us = v; else if(c=='C'){ US_TRANCADA = v; alvo_us = v; } else { US_ABERTA = v; alvo_us = v; } Serial.printf("ok %c %ld\n", c, v); }
      continue;
    }
    if(c=='A'){ alvo_us = US_ABERTA; fim_aberta = agora + ABERTA_MS; bipes(1, 600, 0); Serial.println("aberta"); }
    else if(c=='N'){ bipes(3, 120, 120); Serial.println("negada"); }
    else if(c=='B'){ bipes(1, 150, 0); Serial.println("bipe"); }
    else if(c=='T'){ alvo_us = US_TRANCADA; fim_aberta = 0; Serial.println("trancada"); }
    else if(c=='?'){ Serial.printf("servo=%dus aberta=%d\n", alvo_us, alvo_us==US_ABERTA); }
  }
  if(fim_aberta && agora >= fim_aberta){ alvo_us = US_TRANCADA; fim_aberta = 0; Serial.println("trancada"); }
  if(seq_n){
    if(buz_on && agora - seq_t >= (unsigned long)seq_liga[seq_i]){ digitalWrite(PINO_BUZ, LOW); buz_on = false; seq_t = agora; if(seq_i == seq_n-1){ seq_n = 0; } }
    else if(!buz_on && agora - seq_t >= (unsigned long)seq_desl[seq_i]){ seq_i++; buz_on = true; digitalWrite(PINO_BUZ, HIGH); seq_t = agora; }
  }
  if(agora >= prox_pulso){ prox_pulso = agora + 20; digitalWrite(PINO_SERVO, HIGH); delayMicroseconds(alvo_us); digitalWrite(PINO_SERVO, LOW); }
}

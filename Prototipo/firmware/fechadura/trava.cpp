#include "trava.h"
#include <Arduino.h>
#include "parametros.h"

namespace Trava {
static const uint32_t PWM_HZ = 50, PWM_BITS = 14;
enum Modo : uint8_t { PARADO, ABERTA, PULSOS };
static Modo modo = PARADO;
static uint32_t fim_ms = 0;          // fim da abertura ou do pulso corrente
static uint32_t ultimo_mov_ms = 0;   // fim do ultimo movimento (para o silencio)
static bool teve_mov = false;
static int pulsos_rest = 0;          // pulsos que faltam (contando o corrente)
static volatile uint32_t alvo_us = 1500;  // largura do pulso corrente
static bool pulso_alto = false;      // true = no deslocamento, false = no intervalo de volta

static void angulo(int graus) {
  if (graus < 0) graus = 0;
  if (graus > 180) graus = 180;
  const uint32_t us = SERVO_US_MIN + (uint32_t)((SERVO_US_MAX - SERVO_US_MIN) * (uint32_t)graus / 180u);
  alvo_us = us;
#if !SERVO_PULSO_MANUAL
  const uint32_t duty = (uint32_t)((uint64_t)us * ((1u << PWM_BITS) - 1) / (1000000u / PWM_HZ));
  ledcWrite(PINO_SERVO, duty);
#endif
}

// Buzzer ativo: n bipes de liga_ms separados por desliga_ms.
static int bip_rest = 0; static bool bip_on = false; static uint32_t bip_fim = 0, bip_liga = 0, bip_desl = 0;
static void buzzer(bool on) {
#if PINO_BUZZER >= 0
  digitalWrite(PINO_BUZZER, on ? HIGH : LOW);
#else
  (void)on;
#endif
}
void bipes(int n, uint32_t liga_ms, uint32_t desliga_ms, uint32_t agora) {
  if (n <= 0) return;
  bip_rest = n; bip_liga = liga_ms; bip_desl = desliga_ms; bip_on = true; bip_fim = agora + liga_ms; buzzer(true);
}
static void atualizar_bipes(uint32_t agora) {
  if (!bip_rest || (int32_t)(agora - bip_fim) < 0) return;
  if (bip_on) { buzzer(false); bip_on = false; bip_fim = agora + bip_desl; if (--bip_rest == 0) return; }
  else { buzzer(true); bip_on = true; bip_fim = agora + bip_liga; }
}

void pulso_manual() {
#if SERVO_PULSO_MANUAL
  static uint32_t prox = 0;
  const uint32_t agora = millis();
  if ((int32_t)(agora - prox) < 0) return;
  prox = agora + 20;
  digitalWrite(PINO_SERVO, HIGH); delayMicroseconds(alvo_us); digitalWrite(PINO_SERVO, LOW);
#endif
}

void iniciar() {
#if SERVO_PULSO_MANUAL
  pinMode(PINO_SERVO, OUTPUT); digitalWrite(PINO_SERVO, LOW);
#else
  ledcAttach(PINO_SERVO, PWM_HZ, PWM_BITS);
#endif
#if PINO_BUZZER >= 0
  pinMode(PINO_BUZZER, OUTPUT); digitalWrite(PINO_BUZZER, LOW);
#endif
  angulo(SERVO_ANGULO_TRANCADA);
  modo = PARADO; teve_mov = false;
}

static void fim_movimento(uint32_t agora) {
  modo = PARADO; ultimo_mov_ms = agora; teve_mov = true;
  angulo(SERVO_ANGULO_TRANCADA);
}

void abrir_por(uint32_t ms, uint32_t agora) {
  modo = ABERTA; fim_ms = agora + ms;
  angulo(SERVO_ANGULO_ABERTA);
}

void trancar() { fim_movimento(millis()); }

void pulsos(int n, uint32_t agora) {
  if (n <= 0 || modo == ABERTA) return;
  modo = PULSOS; pulsos_rest = n; pulso_alto = true; fim_ms = agora + SERVO_CONFIRMA_MS;
  angulo(SERVO_ANGULO_TRANCADA + SERVO_ANGULO_CONFIRMA);
}

void atualizar(uint32_t agora) {
  atualizar_bipes(agora);
  if (modo == PARADO) return;
  if ((int32_t)(agora - fim_ms) < 0) return;
  if (modo == ABERTA) { fim_movimento(agora); return; }
  // PULSOS: alterna deslocamento e volta
  if (pulso_alto) {
    angulo(SERVO_ANGULO_TRANCADA);
    pulso_alto = false; fim_ms = agora + SERVO_CONFIRMA_MS;
  } else if (--pulsos_rest > 0) {
    angulo(SERVO_ANGULO_TRANCADA + SERVO_ANGULO_CONFIRMA);
    pulso_alto = true; fim_ms = agora + SERVO_CONFIRMA_MS;
  } else {
    fim_movimento(agora);
  }
}

bool aberta() { return modo == ABERTA; }
bool ocupada(uint32_t agora) {
  if (modo != PARADO) return true;
  return teve_mov && (uint32_t)(agora - ultimo_mov_ms) < (uint32_t)SERVO_SILENCIO_MS;
}
}  // namespace Trava

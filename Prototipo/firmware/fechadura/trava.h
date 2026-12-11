// trava.h -- servo da trava: PWM de 50 Hz por ledc (GPIO 4), maquina de estados sem bloqueio.
// atualizar() e chamado a cada amostra (1 kHz) pela tarefa de amostragem; nao ha delay().
// Movimentos: abrir_por(ms) (destranca e volta), pulsos(n) (n movimentos curtos de confirmacao), trancar().
// Resolucao do PWM: 14 bits em 20 ms (16384 passos de ~1,22 us por passo).
#pragma once
#include <stdint.h>

namespace Trava {
  void iniciar();                              // posicao trancada
  void abrir_por(uint32_t ms, uint32_t agora_ms);
  void trancar();                              // volta a posicao trancada de imediato
  void pulsos(int n, uint32_t agora_ms);       // n movimentos curtos (confirma = 1)
  void atualizar(uint32_t agora_ms);
  void bipes(int n, uint32_t liga_ms, uint32_t desliga_ms, uint32_t agora_ms);   // aviso sonoro (PINO_BUZZER), sem bloqueio
  void pulso_manual();                         // so com SERVO_PULSO_MANUAL: chamar no laco principal
  bool aberta();                               // verdadeiro enquanto destravada
  bool ocupada(uint32_t agora_ms);             // em movimento ou dentro do silencio apos o ultimo movimento
}

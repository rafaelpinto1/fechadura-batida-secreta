// captura.h -- modo de captura do sinal bruto pela serial (Secao 7 do contrato; testes T1 a T3).
// Formato: cabecalho "#CAPTURA v1 fs=<Hz> canais=<C> bits=12\n"; quadros A5 5A | contador (LE16) | N (1..64) | N*C*2 bytes LE
// (amostras 12 bits em 16, intercaladas por sensor) | XOR de todos os bytes desde o contador; fim: quadro com N=0 e a linha
// "#FIM amostras=<n> perdidas=<k>\n". Durante a captura o Wi-Fi/MQTT fica desligado e a deteccao e suspensa.
// Esta placa tem UM sensor: canais deve ser 1. fs deve dividir 1.000.000 (periodo inteiro em us) e, no modo padrao,
// ficar abaixo de ~7000 Hz (limite de analogRead medido). Segundos: 1 a 3600 (limite de sanidade, ajustavel).
#pragma once
#include <Arduino.h>

namespace Captura {
  // Bloqueia ate terminar. Devolve false (e escreve o motivo em p) se os parametros forem invalidos.
  bool executar(Stream& serial, uint32_t fs, uint32_t canais, uint32_t segundos);
}

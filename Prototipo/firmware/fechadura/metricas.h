// metricas.h -- contadores de tempo por etapa (ciclos de CPU) e depuracao assincrona.
// Medir em ciclos (esp_cpu_get_cycle_count, 32 bits, 1 ciclo = 1/f_cpu) evita o truncamento de 1 us de esp_timer,
// grande demais para etapas de poucos us. O tempo medido e de parede: se a tarefa for preemptada no meio da etapa, a
// preempcao entra no maximo. Nao ha divisao nem ponto flutuante no caminho quente.
#pragma once
#include <Arduino.h>
#include "esp_cpu.h"
#include "parametros.h"

struct Estat {
  uint32_t n = 0;
  uint64_t soma = 0;      // ciclos
  uint32_t min = 0xFFFFFFFFu;
  uint32_t max = 0;
  inline void add(uint32_t c) { n++; soma += c; if (c < min) min = c; if (c > max) max = c; }
  void zerar() { n = 0; soma = 0; min = 0xFFFFFFFFu; max = 0; }
};

enum Etapa : uint8_t { M_ADC, M_FILTRO, M_DETECCAO, M_AMOSTRA_TOTAL, M_DECISAO, M_ASSINAR, M_NVS, M_NUM };

namespace Metricas {
  extern Estat e[M_NUM];
  const char* nome(Etapa t);
  void zerar();
  void imprimir(Print& p);
}

#if MEDIR_TEMPOS
  #define MET_INICIO()      uint32_t _mt0 = esp_cpu_get_cycle_count()
  #define MET_FIM(etapa)    Metricas::e[etapa].add(esp_cpu_get_cycle_count() - _mt0)
  #define MET_MARCA(var)    uint32_t var = esp_cpu_get_cycle_count()
  #define MET_FIM_DE(etapa, var) Metricas::e[etapa].add(esp_cpu_get_cycle_count() - (var))
#else
  #define MET_INICIO()
  #define MET_FIM(etapa)
  #define MET_MARCA(var)
  #define MET_FIM_DE(etapa, var)
#endif

// Mensagens de depuracao: produzidas em qualquer tarefa sem bloquear, impressas pelo laco principal.
namespace Depurar {
  extern volatile bool ativo;
  void iniciar();
  void linha(const char* fmt, ...) __attribute__((format(printf, 1, 2)));   // so enfileira se ativo
  void sempre(const char* fmt, ...) __attribute__((format(printf, 1, 2)));  // enfileira mesmo com a depuracao desligada
  void esvaziar(Print& p);
  uint32_t perdidas();
}

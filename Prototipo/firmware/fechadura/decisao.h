// decisao.h -- decisao pelo ritmo (Secao 6.2) e padrao do cadastro (Secao 6.3). Funcoes puras, sem hardware.
// Contas em double (iguais a ferramentas/protocolo.py: intervalos_normalizados, distancia, decidir, padrao_do_cadastro).
#pragma once
#include <stdint.h>
#include "parametros.h"

struct Padrao {
  bool valido = false;
  uint8_t k = 0;                       // numero de batidas (4 a 16)
  float p[K_MAX - 1] = {};             // k-1 intervalos normalizados (somam 1)
  float theta = 0;                     // piso (10% do pico tipico), 0 se nao ha
};

namespace Decisao {
  // Intervalos entre os n inicios, divididos pela duracao total. Exige n >= 2 e inicios estritamente crescentes.
  bool intervalos(const uint32_t* inicios, int n, double* r);
  double distancia(const double* r, const float* p, int n_intervalos);
  // Tentativa contra o padrao: devolve false se n != k (margem indefinida). Caso contrario, *aceita e *margem = delta - d.
  bool decidir(const uint32_t* inicios, int n, const Padrao& pad, double delta, bool* aceita, double* margem);
  // Media dos vetores de intervalos de EXECUCOES_CADASTRO execucoes com o mesmo k. Devolve false se invalido.
  bool padrao_do_cadastro(const uint32_t inicios[EXECUCOES_CADASTRO][BATIDAS_MAX], const uint8_t n[EXECUCOES_CADASTRO], Padrao* out);
  // Mediana (media dos dois centrais se par) de n valores; reordena v.
  double mediana(float* v, int n);
}

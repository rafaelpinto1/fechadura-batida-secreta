// deteccao.h -- envoltoria e regra de inicio de batida (Algoritmo 1 do texto; onsets_rule de Codigo/realcont.py).
//
// Por amostra (custo constante, sem lacos sobre as janelas):
//   y   = filtro passa-faixa(x)                       (4 biquads)
//   m   = media movel de 4 amostras de |y|            (soma corrente em anel de 4)
//   e_t = m                                           (um sensor: a soma dos modulos e o proprio modulo)
//   a_t = media de e nas 8 ultimas amostras           (atraso 0..7)
//   b_t = media de e nas 100 amostras de atraso 13..112   (folga de 5 = atrasos 8..12)
// Anel de e com 113 valores (8 + 5 + 100). As duas somas correntes sao double: o erro de arredondamento de somar e subtrair
// milhoes de valores float acumularia em float. Ha inicio de batida em t quando
//   a_t > rho*(b_t + 1e-9)  E  a_t > theta  E  (t - ultimo inicio) > 100 amostras  E  o anel esta cheio.
// O ultimo inicio so avanca quando um inicio e aceito (como onsets_rule). O instante registrado e t - 8 (comeco da
// janela rapida); so as diferencas importam na decisao.
#pragma once
#include <stdint.h>
#include "filtro.h"
#include "parametros.h"

class Detector {
 public:
  void configurar(const SecaoBiquad s[FILTRO_SECOES], double theta);
  void reiniciar();                               // esvazia anel, somas e estado do filtro (a rede nao entra aqui)
  void definir_piso(double theta) { theta_ = theta; }
  double piso() const { return theta_; }
  // Processa uma amostra do conversor (contagens 0..4095). idx = numero da amostra (cresce de 1 em 1).
  // Devolve true se ha inicio de batida; nesse caso *inicio recebe o instante (idx - 8).
  bool processar(uint16_t raw, uint32_t idx, uint32_t* inicio);
  float envoltoria() const { return e_; }
  double a() const { return a_; }
  double b() const { return b_; }
  bool pronto() const { return cheio_; }

 private:
  FiltroBanda filtro_;
  double theta_ = 0;
  float ma_[N_MA];  int ma_pos_;  double ma_soma_;
  float anel_[N_BUF]; int cab_;   // cab_ = posicao do valor mais recente
  uint32_t n_ = 0;                // valores de e ja inseridos
  double soma_a_, soma_b_;
  float e_ = 0; double a_ = 0, b_ = 0;
  bool cheio_ = false;
  int64_t ultimo_ = -1000000000LL;
};

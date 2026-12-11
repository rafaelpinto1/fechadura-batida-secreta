#include "deteccao.h"
#include <math.h>
#include <string.h>
#include "metricas.h"

void Detector::configurar(const SecaoBiquad s[FILTRO_SECOES], double theta) {
  filtro_.configurar(s);
  theta_ = theta;
  reiniciar();
}

void Detector::reiniciar() {
  filtro_.reiniciar();
  memset(ma_, 0, sizeof(ma_)); ma_pos_ = 0; ma_soma_ = 0;
  memset(anel_, 0, sizeof(anel_)); cab_ = 0;
  n_ = 0; soma_a_ = 0; soma_b_ = 0;
  e_ = 0; a_ = 0; b_ = 0; cheio_ = false;
  ultimo_ = -1000000000LL;
}

bool Detector::processar(uint16_t raw, uint32_t idx, uint32_t* inicio) {
  MET_MARCA(t0);
  const float y = filtro_.processar((float)raw);
  MET_MARCA(t1);
  MET_FIM_DE(M_FILTRO, t0);

  // media movel de 4 amostras de |y|
  const float ab = fabsf(y);
  ma_soma_ += (double)ab - (double)ma_[ma_pos_];
  ma_[ma_pos_] = ab;
  ma_pos_ = (ma_pos_ + 1) % N_MA;
  const float e = (float)(ma_soma_ / N_MA);
  e_ = e;

  // anel de e e somas correntes. Antes de gravar: o valor que vai sair da janela lenta (atraso 112 -> 113) esta na
  // posicao que sera sobrescrita.
  const int nova = (cab_ + 1) % N_BUF;
  const double sai_b = anel_[nova];                         // atraso 113 depois da insercao (zero enquanto nao encheu)
  anel_[nova] = e;
  cab_ = nova;
  n_++;
  auto lag = [&](int k) -> double { return anel_[(cab_ - k + N_BUF * 2) % N_BUF]; };
  soma_a_ += (double)e - lag(N_JR);                          // entra atraso 0, sai o que passou ao atraso 8
  soma_b_ += lag(N_JR + N_FOLGA) - sai_b;                    // entra o que passou ao atraso 13, sai o do atraso 113
  a_ = soma_a_ / N_JR;
  b_ = soma_b_ / N_JL;
  if (n_ >= (uint32_t)N_BUF) cheio_ = true;

  bool ini = false;
  if (cheio_ && a_ > RAZAO_RHO * (b_ + EPS_RAZAO) && a_ > theta_ && ((int64_t)idx - ultimo_) > N_REFRATARIO) {
    ultimo_ = idx;
    *inicio = idx - N_JR;
    ini = true;
  }
  MET_FIM_DE(M_DETECCAO, t1);
  return ini;
}

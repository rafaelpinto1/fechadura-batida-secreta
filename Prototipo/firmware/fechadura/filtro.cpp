#include "filtro.h"
#include <math.h>
#include <complex>
#include <algorithm>

typedef std::complex<double> cd;

bool FiltroBanda::projetar(double lo, double hi, double fs, SecaoBiquad out[FILTRO_SECOES]) {
  if (!(lo > 0 && hi > lo && hi < fs / 2)) return false;
  const double wlo = 2 * fs * tan(M_PI * lo / fs);          // pre-distorcao (rad/s analogicos)
  const double whi = 2 * fs * tan(M_PI * hi / fs);
  const double bw = whi - wlo;
  const double wo = sqrt(wlo * whi);
  const int N = FILTRO_SECOES;                              // ordem do prototipo = numero de secoes
  cd zs[FILTRO_SECOES];
  int nz = 0;
  for (int k = 0; k < N; k++) {                             // polos do passa-baixa de Butterworth (semiplano esquerdo)
    const double ang = M_PI * (2 * k + N + 1) / (2.0 * N);
    const cd p(cos(ang), sin(ang));
    const cd q = p * (bw / 2);
    const cd r = sqrt(q * q - cd(wo * wo, 0));
    const cd bp[2] = {q + r, q - r};                        // passa-baixa -> passa-faixa: 2 polos por polo
    for (int j = 0; j < 2; j++) {
      const cd z = (cd(2 * fs, 0) + bp[j]) / (cd(2 * fs, 0) - bp[j]);   // bilinear
      if (z.imag() > 0 && nz < N) zs[nz++] = z;             // um de cada par conjugado
    }
  }
  if (nz != N) return false;
  std::sort(zs, zs + N, [](const cd& a, const cd& b) { return std::abs(a) < std::abs(b); });
  const double W0 = 2 * atan(wo / (2 * fs));                // frequencia digital correspondente ao centro analogico
  for (int i = 0; i < N; i++) {
    const double a1 = -2 * zs[i].real();
    const double a2 = std::norm(zs[i]);
    const cd e1 = std::polar(1.0, -W0), e2 = std::polar(1.0, -2 * W0);
    const cd num = cd(1, 0) - e2;                           // 1 - z^-2
    const cd den = cd(1, 0) + a1 * e1 + a2 * e2;
    const double g = std::abs(den) / std::abs(num);         // ganho unitario na central
    out[i].b0 = (float)g; out[i].b1 = 0.0f; out[i].b2 = (float)(-g);
    out[i].a1 = (float)a1; out[i].a2 = (float)a2;
  }
  return true;
}

double FiltroBanda::magnitude(const SecaoBiquad s[FILTRO_SECOES], double f, double fs) {
  const double w = 2 * M_PI * f / fs;
  const cd e1 = std::polar(1.0, -w), e2 = std::polar(1.0, -2 * w);
  double m = 1.0;
  for (int i = 0; i < FILTRO_SECOES; i++) {
    const cd num = (double)s[i].b0 + (double)s[i].b1 * e1 + (double)s[i].b2 * e2;
    const cd den = 1.0 + (double)s[i].a1 * e1 + (double)s[i].a2 * e2;
    m *= std::abs(num) / std::abs(den);
  }
  return m;
}

void FiltroBanda::configurar(const SecaoBiquad s[FILTRO_SECOES]) {
  for (int i = 0; i < FILTRO_SECOES; i++) s_[i] = s[i];
  for (int i = 0; i < FILTRO_SECOES; i++) { z1_[i] = 0; z2_[i] = 0; }
  primeira_ = true;
}

float FiltroBanda::processar(float x) {
  if (primeira_) {                                          // regime para entrada constante: a saida da secao 0 e 0
    primeira_ = false;
    z1_[0] = (s_[0].b1 + s_[0].b2) * x;
    z2_[0] = s_[0].b2 * x;
    for (int i = 1; i < FILTRO_SECOES; i++) { z1_[i] = 0; z2_[i] = 0; }
  }
  float v = x;
  for (int i = 0; i < FILTRO_SECOES; i++) {
    const SecaoBiquad& c = s_[i];
    const float y = c.b0 * v + z1_[i];
    z1_[i] = c.b1 * v - c.a1 * y + z2_[i];
    z2_[i] = c.b2 * v - c.a2 * y;
    v = y;
  }
  return v;
}

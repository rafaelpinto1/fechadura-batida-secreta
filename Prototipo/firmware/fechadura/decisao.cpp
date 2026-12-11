#include "decisao.h"
#include <math.h>
#include <algorithm>

namespace Decisao {

bool intervalos(const uint32_t* t, int n, double* r) {
  if (n < 2) return false;
  const double total = (double)t[n - 1] - (double)t[0];
  if (total <= 0) return false;
  for (int i = 0; i < n - 1; i++) {
    if (t[i + 1] <= t[i]) return false;
    r[i] = ((double)t[i + 1] - (double)t[i]) / total;
  }
  return true;
}

double distancia(const double* r, const float* p, int n) {
  double s = 0;
  for (int i = 0; i < n; i++) { const double d = r[i] - (double)p[i]; s += d * d; }
  return sqrt(s);
}

bool decidir(const uint32_t* t, int n, const Padrao& pad, double delta, bool* aceita, double* margem) {
  if (!pad.valido || n != pad.k) return false;
  double r[BATIDAS_MAX];
  if (!intervalos(t, n, r)) return false;
  const double d = distancia(r, pad.p, n - 1);
  *aceita = d <= delta;
  *margem = delta - d;
  return true;
}

bool padrao_do_cadastro(const uint32_t t[EXECUCOES_CADASTRO][BATIDAS_MAX], const uint8_t n[EXECUCOES_CADASTRO], Padrao* out) {
  const int k = n[0];
  if (k < K_MIN || k > K_MAX) return false;
  double soma[BATIDAS_MAX] = {};
  for (int e = 0; e < EXECUCOES_CADASTRO; e++) {
    if (n[e] != k) return false;
    double r[BATIDAS_MAX];
    if (!intervalos(t[e], k, r)) return false;
    for (int i = 0; i < k - 1; i++) soma[i] += r[i];
  }
  out->k = (uint8_t)k;
  for (int i = 0; i < k - 1; i++) out->p[i] = (float)(soma[i] / EXECUCOES_CADASTRO);
  for (int i = k - 1; i < K_MAX - 1; i++) out->p[i] = 0;
  out->valido = true;
  return true;
}

double mediana(float* v, int n) {
  if (n <= 0) return 0;
  std::sort(v, v + n);
  if (n & 1) return v[n / 2];
  return ((double)v[n / 2 - 1] + (double)v[n / 2]) / 2.0;
}

}  // namespace Decisao

// filtro.h -- Butterworth passa-faixa de ordem 4 em 4 secoes biquad (forma direta II transposta, float).
// Projeto no proprio firmware (faixa configuravel): prototipo analogico passa-baixa de ordem 4 -> transformacao
// passa-faixa -> bilinear com pre-distorcao (a mesma de scipy.signal.butter(4, [lo, hi], 'band', fs=fs)). Cada secao
// tem zeros em z=+1 e z=-1 (b = g*[1 0 -1]) e um par de polos conjugados; g normaliza a secao a ganho 1 na frequencia
// central, de modo que o ganho total na central e 1. O espelho em Python (referencia/modelo_ref.py) usa a mesma conta e
// e conferido contra scipy; no autoteste o firmware compara a resposta em frequencia com a de scipy.
// Em float: a ESP32-P4 tem FPU so de precisao simples; o projeto usa double uma vez (nao no caminho quente).
#pragma once
#include <stdint.h>

constexpr int FILTRO_SECOES = 4;

struct SecaoBiquad { float b0, b1, b2, a1, a2; };

class FiltroBanda {
 public:
  // Projeta as secoes. Devolve false se 0 < lo < hi < fs/2 nao vale.
  static bool projetar(double lo_hz, double hi_hz, double fs_hz, SecaoBiquad out[FILTRO_SECOES]);
  // |H(e^{j2pi f/fs})| da cascata, em double (so para conferencia).
  static double magnitude(const SecaoBiquad s[FILTRO_SECOES], double f_hz, double fs_hz);

  void configurar(const SecaoBiquad s[FILTRO_SECOES]);
  void reiniciar() { primeira_ = true; }       // a proxima amostra inicializa o estado em regime para entrada constante
  float processar(float x);                    // 4 secoes, custo constante

 private:
  SecaoBiquad s_[FILTRO_SECOES] = {};
  float z1_[FILTRO_SECOES] = {};
  float z2_[FILTRO_SECOES] = {};
  bool primeira_ = true;
};

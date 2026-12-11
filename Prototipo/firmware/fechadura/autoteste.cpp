#include "autoteste.h"
#include <math.h>
#include <string.h>
#include <stdio.h>
#include "esp_timer.h"
#include "assinatura.h"
#include "deteccao.h"
#include "decisao.h"
#include "eventos.h"
#include "filtro.h"
#include "metricas.h"
#include "autoteste_vetores.h"

namespace Autoteste {

// Gerador de sinal: identico ao Gerador de referencia/modelo_ref.py (xorshift32 + rajadas de 250 Hz com decaimento inteiro).
struct Gerador {
  uint32_t x; int amp[AT_COMP]; uint32_t ini[16]; int n_ini; uint32_t i;
  void iniciar(const AtCaso& c) {
    x = AT_SEED; n_ini = c.n_ini; i = 0;
    for (int k = 0; k < c.n_ini; k++) ini[k] = (uint32_t)c.ini_ms[k] * AT_FS / 1000u;
    int a = AT_AMP0;
    for (int j = 0; j < AT_COMP; j++) { amp[j] = a; a = (a * AT_DECAI_NUM) >> 8; }
  }
  uint16_t proximo() {
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    static const int TOM[4] = {0, 1, 0, -1};
    int v = 2048 + (int)(x % (2u * AT_RUIDO + 1u)) - AT_RUIDO;
    for (int k = 0; k < n_ini; k++) {
      const int j = (int)i - (int)ini[k];
      if (j >= 0 && j < AT_COMP) v += amp[j] * TOM[j & 3];
    }
    i++;
    if (v < 0) v = 0;
    if (v > 4095) v = 4095;
    return (uint16_t)v;
  }
};

struct Saida { uint8_t n; uint32_t onset[BATIDAS_MAX]; float pico[BATIDAS_MAX]; };

static Detector det;
static Gerador ger;
static uint64_t ciclos_total = 0; static uint32_t amostras_total = 0;

static void rodar_caso(const SecaoBiquad* s, const AtCaso& c, double theta, Saida* o) {
  det.configurar(s, theta);
  ger.iniciar(c);
  o->n = 0;
  const uint32_t total = (uint32_t)c.dur_ms * AT_FS / 1000u;
  for (uint32_t i = 0; i < total; i++) {
    const uint32_t idx = i + 1;
    const uint16_t raw = ger.proximo();
    uint32_t on = 0;
    const uint32_t t0 = esp_cpu_get_cycle_count();
    const bool ini = det.processar(raw, idx, &on);
    ciclos_total += esp_cpu_get_cycle_count() - t0; amostras_total++;
    const float e = det.envoltoria();
    if (ini && o->n < BATIDAS_MAX) { o->onset[o->n] = on; o->pico[o->n] = e; o->n++; }
    if (o->n && (idx - o->onset[o->n - 1]) < (uint32_t)N_PICO_JAN && e > o->pico[o->n - 1]) o->pico[o->n - 1] = e;
  }
}

static int ok_n = 0, falha_n = 0;
static void marca(Print& p, bool ok, const char* nome, const char* detalhe = "") {
  if (ok) ok_n++; else falha_n++;
  p.printf("%s %s %s\n", ok ? "  ok   " : "  FALHA", nome, detalhe);
}

static bool onsets_iguais(const Saida& o, const AtEsperado& e, char* det_txt, size_t cap) {
  if (o.n != e.n) { snprintf(det_txt, cap, "n=%u esperado=%u", (unsigned)o.n, (unsigned)e.n); return false; }
  for (int i = 0; i < o.n; i++) {
    const int d = (int)o.onset[i] - e.onset[i];
    if (d > AT_TOL_ONSET || d < -AT_TOL_ONSET) { snprintf(det_txt, cap, "inicio %d: %lu esperado %ld", i, (unsigned long)o.onset[i], (long)e.onset[i]); return false; }
    const float tol = 0.03f * e.pico[i] + 0.5f;
    if (fabsf(o.pico[i] - e.pico[i]) > tol) { snprintf(det_txt, cap, "pico %d: %.2f esperado %.2f", i, (double)o.pico[i], (double)e.pico[i]); return false; }
  }
  return true;
}

bool executar(Print& p) {
  ok_n = 0; falha_n = 0; ciclos_total = 0; amostras_total = 0;
  char txt[96];
  p.println("#AUTOTESTE inicio");

  // 1. filtro: resposta em frequencia contra scipy.signal.butter(4, [225, 375], fs=1000)
  SecaoBiquad s[FILTRO_SECOES];
  const bool proj = FiltroBanda::projetar(225.0, 375.0, AT_FS, s);
  marca(p, proj, "filtro: projeto");
  double pior = 0;
  for (int i = 0; i < AT_N_FREQ; i++) {
    const double d = fabs(FiltroBanda::magnitude(s, AT_FREQ_HZ[i], AT_FS) - AT_MAG_SCIPY[i]);
    if (d > pior) pior = d;
  }
  snprintf(txt, sizeof(txt), "desvio maximo %.2e (tol %.2e)", pior, (double)AT_TOL_MAG);
  marca(p, pior <= AT_TOL_MAG, "filtro: resposta em frequencia", txt);

  // 2. cadastro: tres execucoes com o piso provisorio
  static Saida saida[AT_N_CAD + AT_N_TESTES];
  uint32_t cad_in[EXECUCOES_CADASTRO][BATIDAS_MAX]; uint8_t cad_n[EXECUCOES_CADASTRO];
  float picos[EXECUCOES_CADASTRO * BATIDAS_MAX]; int np = 0;
  for (int c = 0; c < AT_N_CAD; c++) {
    rodar_caso(s, AT_CASOS[c], AT_PISO_PROV, &saida[c]);
    const bool ok = onsets_iguais(saida[c], AT_ESP[c], txt, sizeof(txt));
    char nome[48]; snprintf(nome, sizeof(nome), "inicios de batida: %s", AT_CASOS[c].nome);
    marca(p, ok, nome, ok ? "" : txt);
    cad_n[c] = saida[c].n;
    memcpy(cad_in[c], saida[c].onset, sizeof(cad_in[c]));
    for (int i = 0; i < saida[c].n; i++) picos[np++] = saida[c].pico[i];
  }
  Padrao pad;
  const bool pad_ok = Decisao::padrao_do_cadastro(cad_in, cad_n, &pad);
  marca(p, pad_ok && pad.k == AT_K, "padrao do cadastro: k");
  double dp = 0;
  for (int i = 0; i < AT_K - 1 && pad_ok; i++) dp = fmax(dp, fabs((double)pad.p[i] - (double)AT_PADRAO[i]));
  snprintf(txt, sizeof(txt), "desvio maximo %.4f (tol %.3f)", dp, (double)AT_TOL_PADRAO);
  marca(p, pad_ok && dp <= AT_TOL_PADRAO, "padrao do cadastro: intervalos", txt);
  const double tip = Decisao::mediana(picos, np);
  const double theta = PISO_FRACAO * tip;
  snprintf(txt, sizeof(txt), "theta=%.3f esperado=%.3f", theta, (double)AT_THETA);
  marca(p, fabs(theta - AT_THETA) <= 0.03 * AT_THETA + 0.2, "piso theta (10% da mediana dos picos)", txt);
  pad.theta = (float)theta;

  // 3. tentativas e decisao
  for (int t = 0; t < AT_N_TESTES; t++) {
    const int c = AT_N_CAD + t;
    rodar_caso(s, AT_CASOS[c], (double)pad.theta, &saida[c]);
    char nome[64];
    const bool ok1 = onsets_iguais(saida[c], AT_ESP[c], txt, sizeof(txt));
    snprintf(nome, sizeof(nome), "inicios de batida: %s", AT_CASOS[c].nome);
    marca(p, ok1, nome, ok1 ? "" : txt);
    bool aceita = false; double margem = 0;
    const bool tem = Decisao::decidir(saida[c].onset, saida[c].n, pad, AT_DELTA, &aceita, &margem);
    const AtDecisao& d = AT_DEC[t];
    bool ok2 = (tem == d.tem_margem);
    if (ok2 && tem) ok2 = (aceita == d.aceita) && fabs(margem - d.margem) <= AT_TOL_MARGEM;
    if (tem) snprintf(txt, sizeof(txt), "aceita=%d margem=%+.4f esperado aceita=%d margem=%+.4f", (int)aceita, margem, (int)d.aceita, (double)d.margem);
    else snprintf(txt, sizeof(txt), "sem margem (n diferente de k)");
    snprintf(nome, sizeof(nome), "decisao: %s", AT_CASOS[c].nome);
    marca(p, ok2, nome, txt);
  }
  snprintf(txt, sizeof(txt), "%.3f us por amostra (media, %lu amostras)", amostras_total ? (double)ciclos_total / amostras_total / ESP.getCpuFreqMHz() : 0.0,
           (unsigned long)amostras_total);
  p.printf("  info   custo do detector no autoteste: %s\n", txt);

  // 4. HMAC-SHA256
  uint8_t chave[32];
  Assinatura::hex_para_bytes(AT_CHAVE_HEX, 32, chave);
  char mac[65];
  Assinatura::mac_hex(chave, 32, (const uint8_t*)AT_HMAC_MSG, strlen(AT_HMAC_MSG), mac);
  marca(p, strcmp(mac, AT_HMAC_ESP) == 0, "HMAC-SHA256 (contra hashlib)");
  marca(p, Assinatura::igual_constante((const uint8_t*)mac, (const uint8_t*)AT_HMAC_ESP, 64), "comparacao em tempo constante: iguais");
  mac[3] ^= 1;
  marca(p, !Assinatura::igual_constante((const uint8_t*)mac, (const uint8_t*)AT_HMAC_ESP, 64), "comparacao em tempo constante: diferentes");

  // 5. verificacao de comando contra ferramentas/protocolo.py
  for (int i = 0; i < AT_N_CMD; i++) {
    const AtCmd& c = AT_CMD[i];
    Assinatura::Comando cmd;
    const Assinatura::Motivo m = Assinatura::verificar_comando((const uint8_t*)c.msg, strlen(c.msg), chave, 32, "porta1", c.agora, c.ultimo, &cmd);
    char nome[64]; snprintf(nome, sizeof(nome), "comando: %s", c.nome);
    snprintf(txt, sizeof(txt), "obtido=%s esperado=%s", Assinatura::nome(m), c.motivo);
    marca(p, strcmp(Assinatura::nome(m), c.motivo) == 0, nome, txt);
  }

  // 6. corpo e mensagem de evento
  for (int i = 0; i < AT_N_EV; i++) {
    const AtEvento& a = AT_EV[i];
    EventoPend ev; ev.t_us = 1000000; ev.seq = a.seq; ev.origem = a.origem; ev.resultado = a.resultado; ev.n = a.n; ev.tem_m = a.tem_m; ev.m = a.m;
    const int64_t agora_us = ev.t_us + a.idade_us;
    char corpo[TAMANHO_MAX_MSG], msg[TAMANHO_MAX_MSG + 8];
    Eventos::formatar_corpo(ev, "porta1", AT_EV_AGORA_UNIX, agora_us, corpo, sizeof(corpo));
    Eventos::montar_mensagem(ev, chave, 32, "porta1", AT_EV_AGORA_UNIX, agora_us, msg, sizeof(msg));
    char nome[48]; snprintf(nome, sizeof(nome), "evento %d: corpo", i);
    marca(p, strcmp(corpo, a.corpo) == 0, nome, strcmp(corpo, a.corpo) ? corpo : "");
    snprintf(nome, sizeof(nome), "evento %d: mensagem assinada", i);
    marca(p, strcmp(msg, a.msg) == 0, nome);
  }

  p.printf("#AUTOTESTE fim: %d ok, %d falhas -> %s\n", ok_n, falha_n, falha_n ? "FALHOU" : "PASSOU");
  return falha_n == 0;
}
}  // namespace Autoteste

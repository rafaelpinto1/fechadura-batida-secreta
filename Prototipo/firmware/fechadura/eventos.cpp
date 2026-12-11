#include "eventos.h"
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "armazenamento.h"
#include "assinatura.h"

namespace Eventos {
static EventoPend fila[FILA_EVENTOS];
static uint32_t ini = 0, qtd = 0, descart = 0;
static uint32_t ultimo = 0, reservado = 0;
static SemaphoreHandle_t mx = nullptr;

void iniciar() {
  if (!mx) mx = xSemaphoreCreateMutex();
  const uint32_t gravado = Armazenamento::ler_seq_reservado();
  ultimo = gravado;                                   // o proximo s e ultimo + 1
  reservado = gravado + BLOCO_SEQ;
  Armazenamento::gravar_seq_reservado(reservado);
}

uint32_t criar(Origem o, Resultado r, uint8_t n, bool tem_m, float m) {
  xSemaphoreTake(mx, portMAX_DELAY);
  uint32_t s = 0;
  if (ultimo < 4294967295u) {
    if (ultimo >= reservado) { reservado += BLOCO_SEQ; Armazenamento::gravar_seq_reservado(reservado); }
    s = ++ultimo;
    EventoPend e;
    e.t_us = esp_timer_get_time(); e.seq = s; e.origem = o; e.resultado = r; e.n = n; e.tem_m = tem_m; e.m = m;
    if (qtd == FILA_EVENTOS) { ini = (ini + 1) % FILA_EVENTOS; qtd--; descart++; }     // cheia: descarta o mais antigo
    fila[(ini + qtd) % FILA_EVENTOS] = e;
    qtd++;
  }
  xSemaphoreGive(mx);
  return s;
}

bool espiar(EventoPend* e) {
  xSemaphoreTake(mx, portMAX_DELAY);
  const bool ok = qtd > 0;
  if (ok) *e = fila[ini];
  xSemaphoreGive(mx);
  return ok;
}
void remover_primeiro() {
  xSemaphoreTake(mx, portMAX_DELAY);
  if (qtd > 0) { ini = (ini + 1) % FILA_EVENTOS; qtd--; }
  xSemaphoreGive(mx);
}
uint32_t tamanho() { return qtd; }
uint32_t descartados() { return descart; }
uint32_t ultimo_seq() { return ultimo; }

bool avancar_seq(uint32_t minimo) {
  xSemaphoreTake(mx, portMAX_DELAY);
  const bool mudou = minimo > ultimo && minimo < 4294967295u - BLOCO_SEQ;
  if (mudou) { ultimo = minimo; reservado = minimo + BLOCO_SEQ; Armazenamento::gravar_seq_reservado(reservado); }
  xSemaphoreGive(mx);
  return mudou;
}

static const char* const ORIG[] = {"batida", "painel", "serial"};
static const char* const RES[] = {"aceito", "rejeitado", "bloqueado", "cadastro"};

size_t formatar_corpo(const EventoPend& ev, const char* id, int64_t agora_unix, int64_t agora_us, char* buf, size_t cap) {
  int64_t idade_us = agora_us - ev.t_us;
  if (idade_us < 0) idade_us = 0;
  const int64_t t = agora_unix - idade_us / 1000000;
  const int q = idade_us > (int64_t)FILA_Q_ESPERA_US ? 1 : 0;
  char ms[16];
  if (ev.tem_m) {
    snprintf(ms, sizeof(ms), "%.3f", (double)ev.m);
    if (strcmp(ms, "-0.000") == 0) strcpy(ms, "0.000");
  } else {
    strcpy(ms, "null");
  }
  const int w = snprintf(buf, cap, "{\"v\":1,\"d\":\"%s\",\"s\":%lu,\"e\":%lld,\"t\":%lld,\"o\":\"%s\",\"r\":\"%s\",\"n\":%u,\"m\":%s,\"q\":%d}",
                         id, (unsigned long)ev.seq, (long long)agora_unix, (long long)t, ORIG[ev.origem], RES[ev.resultado],
                         (unsigned)ev.n, ms, q);
  if (w < 0 || (size_t)w >= cap) return 0;
  return (size_t)w;
}

size_t montar_mensagem(const EventoPend& ev, const uint8_t* chave, size_t n_chave, const char* id, int64_t agora_unix,
                       int64_t agora_us, char* buf, size_t cap) {
  char corpo[TAMANHO_MAX_MSG];
  const size_t n = formatar_corpo(ev, id, agora_unix, agora_us, corpo, sizeof(corpo));
  if (!n) return 0;
  return Assinatura::assinar(chave, n_chave, corpo, n, buf, cap);
}
}  // namespace Eventos

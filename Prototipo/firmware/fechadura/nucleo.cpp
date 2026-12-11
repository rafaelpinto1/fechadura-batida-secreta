#include "nucleo.h"
#include <math.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "amostragem.h"
#include "armazenamento.h"
#include "eventos.h"
#include "metricas.h"
#include "trava.h"

namespace Nucleo {

struct Cmd { CmdTipo tipo; Origem origem; uint8_t n; uint32_t inicios[BATIDAS_MAX]; };
static QueueHandle_t fila_cmd = nullptr;

static Detector det;
static Padrao pad;
static const double DELTA = DELTA_TOLERANCIA;
static uint32_t idx = 0;

static volatile EstadoPorta est = EST_TRANCADA;
static int rejeicoes = 0;
static uint32_t bloq_fim_ms = 0;
static Contadores cont = {};

struct Tent { bool ativa; uint8_t n; uint32_t inicio[BATIDAS_MAX]; float pico[BATIDAS_MAX]; uint32_t ultimo_idx; };
static Tent tent = {};

// cadastro
static bool cad = false;
static Origem cad_origem = ORIG_SERIAL;
static uint8_t cad_exec = 0;
static uint32_t cad_inicios[EXECUCOES_CADASTRO][BATIDAS_MAX];
static uint8_t cad_n[EXECUCOES_CADASTRO];
static float cad_picos[EXECUCOES_CADASTRO * BATIDAS_MAX];
static int cad_npicos = 0;
static uint32_t cad_expira_ms = 0;

// telemetria (acumula na tarefa de amostragem)
static double tel_soma = 0; static uint32_t tel_n = 0; static float tel_pico = 0;
static volatile bool tel_pedido = false, tel_pronta = false;
static uint32_t tel_pico_out = 0; static float tel_fundo_out = 0;

bool projetar_filtro(SecaoBiquad* s) { return FiltroBanda::projetar(FAIXA_FILTRO_LO_HZ, FAIXA_FILTRO_HI_HZ, FS_HZ, s); }

EstadoPorta estado() { return est; }
const char* nome_estado(EstadoPorta e) { static const char* N[] = {"trancada", "aberta", "bloqueada"}; return N[e]; }
bool cadastro_ativo() { return cad; }
uint8_t cadastro_execucoes() { return cad_exec; }
const Padrao& padrao() { return pad; }
double delta() { return DELTA; }
Contadores contadores() { return cont; }

static double piso_vigente() { return (pad.valido && pad.theta > 0) ? (double)pad.theta : (double)PISO_PROVISORIO; }

void iniciar() {
  if (!fila_cmd) fila_cmd = xQueueCreate(8, sizeof(Cmd));
  pad = Padrao();
  Armazenamento::carregar_padrao(&pad);
  SecaoBiquad s[FILTRO_SECOES];
  projetar_filtro(s);
  det.configurar(s, piso_vigente());
  Trava::iniciar();
  est = EST_TRANCADA; rejeicoes = 0; cad = false; tent.ativa = false; idx = 0;
}

void retomar() {
  det.reiniciar(); det.definir_piso(piso_vigente());
  tent.ativa = false; idx = 0;
  Amostragem::definir_cb(&amostra);
}

bool comando(CmdTipo t, Origem o) {
  Cmd c = {}; c.tipo = t; c.origem = o;
  return xQueueSend(fila_cmd, &c, 0) == pdTRUE;
}

bool tentativa_externa(const uint32_t* inicios_ms, uint8_t n) {
  if (n == 0 || n > BATIDAS_MAX) return false;
  Cmd c = {}; c.tipo = CMD_TENTATIVA; c.origem = ORIG_BATIDA; c.n = n;
  memcpy(c.inicios, inicios_ms, sizeof(uint32_t) * n);
  return xQueueSend(fila_cmd, &c, 0) == pdTRUE;
}

void telemetria_pedir() { tel_pronta = false; tel_pedido = true; }
bool telemetria_ler(uint32_t* pico, float* fundo) {
  if (!tel_pronta) return false;
  *pico = tel_pico_out; *fundo = tel_fundo_out; tel_pronta = false;
  return true;
}

// ---------------------------------------------------------------------------------------------------------------------
static void evento(Origem o, Resultado r, uint8_t n, bool tem_m, double m) { Eventos::criar(o, r, n, tem_m, (float)m); }

static void destrancar(uint32_t agora) {
  Trava::abrir_por(TEMPO_ABERTA_MS, agora);
  Trava::bipes(1, 600, 0, agora);
  est = EST_ABERTA;
}

static void falhar_cadastro(uint32_t agora, const char* motivo) {
  Depurar::linha("CADASTRO falhou: %s", motivo);
  Depurar::sempre("#RES r=cadastro_falhou motivo=%s", motivo);
  Trava::bipes(3, 120, 120, agora);
  cad = false; cad_exec = 0; cad_npicos = 0;
  evento(cad_origem, RES_REJEITADO, 0, false, 0);
  Trava::pulsos(SERVO_FALHA_PULSOS, agora);
}

static void concluir_cadastro(uint32_t agora) {
  Padrao novo;
  if (!Decisao::padrao_do_cadastro(cad_inicios, cad_n, &novo)) { falhar_cadastro(agora, "padrao invalido"); return; }
  const double tipico = Decisao::mediana(cad_picos, cad_npicos);
  novo.theta = (float)(PISO_FRACAO * tipico);
  if (!(novo.theta > 0)) { falhar_cadastro(agora, "pico nulo"); return; }
  pad = novo;
  Armazenamento::salvar_padrao(pad);
  det.definir_piso(pad.theta);
  cad = false; cad_exec = 0; cad_npicos = 0; rejeicoes = 0;
  cont.cadastros++;
  evento(cad_origem, RES_CADASTRO, pad.k, false, 0);
  Trava::pulsos(1, agora);
  Trava::bipes(1, 150, 0, agora);
  Depurar::sempre("#RES r=cadastro n=%u", (unsigned)pad.k);
  Depurar::linha("CADASTRO ok k=%u theta=%.2f (pico tipico %.2f)", (unsigned)pad.k, (double)pad.theta, tipico);
}

static void finalizar_tentativa(uint32_t agora) {
  tent.ativa = false;
  const uint8_t n = tent.n;
  cont.tentativas++;
  if (cad) {
    const bool valido = n >= K_MIN && n <= K_MAX && (cad_exec == 0 || n == cad_n[0]);
    double r[BATIDAS_MAX];
    if (!valido || !Decisao::intervalos(tent.inicio, n, r)) { falhar_cadastro(agora, "execucao invalida ou k diferente"); return; }
    memcpy(cad_inicios[cad_exec], tent.inicio, sizeof(uint32_t) * n);
    cad_n[cad_exec] = n;
    for (int i = 0; i < n; i++) cad_picos[cad_npicos++] = tent.pico[i];
    cad_exec++;
    Depurar::linha("CADASTRO execucao %u/%d k=%u", (unsigned)cad_exec, EXECUCOES_CADASTRO, (unsigned)n);
    if (cad_exec >= EXECUCOES_CADASTRO) concluir_cadastro(agora);
    else { Trava::pulsos(1, agora); Trava::bipes(1, 150, 0, agora); Depurar::sempre("#RES r=cadastro_exec i=%u n=%u", (unsigned)cad_exec, (unsigned)n); }
    return;
  }
  if (est == EST_BLOQUEADA) {
    cont.bloqueadas++;
    evento(ORIG_BATIDA, RES_BLOQUEADO, n, false, 0);
    Depurar::linha("TENT n=%u bloqueada (nao verificada)", (unsigned)n);
    Depurar::sempre("#RES r=bloqueado n=%u resta=%ld", (unsigned)n, (long)((int32_t)(bloq_fim_ms - agora) / 1000));
    return;
  }
  if (!pad.valido) { cont.sem_padrao++; Depurar::linha("TENT n=%u ignorada: nao ha padrao cadastrado", (unsigned)n); Depurar::sempre("#RES r=sem_padrao n=%u", (unsigned)n); return; }
  MET_INICIO();
  bool aceita = false; double margem = 0;
  const bool tem_m = Decisao::decidir(tent.inicio, n, pad, DELTA, &aceita, &margem);
  MET_FIM(M_DECISAO);
  if (tem_m && aceita) {
    cont.aceitas++; rejeicoes = 0;
    destrancar(agora);
    evento(ORIG_BATIDA, RES_ACEITO, n, true, margem);
    Depurar::linha("TENT n=%u margem=%+.4f -> ACEITA", (unsigned)n, margem);
    Depurar::sempre("#RES r=aceito n=%u m=%+.4f", (unsigned)n, margem);
  } else {
    cont.rejeitadas++; rejeicoes++;
    evento(ORIG_BATIDA, RES_REJEITADO, n, tem_m, margem);
    if (tem_m) Depurar::linha("TENT n=%u margem=%+.4f -> REJEITA (%d seguidas)", (unsigned)n, margem, rejeicoes);
    else Depurar::linha("TENT n=%u (esperado %u) -> REJEITA (%d seguidas)", (unsigned)n, (unsigned)pad.k, rejeicoes);
    Trava::bipes(3, 120, 120, agora);
    if (tem_m) Depurar::sempre("#RES r=rejeitado n=%u m=%+.4f rej=%d k=%u", (unsigned)n, margem, rejeicoes, (unsigned)pad.k);
    else Depurar::sempre("#RES r=rejeitado n=%u m=nd rej=%d k=%u", (unsigned)n, rejeicoes, (unsigned)pad.k);
    if (rejeicoes >= REJEICOES_BLOQUEIO) { est = EST_BLOQUEADA; bloq_fim_ms = agora + TEMPO_BLOQUEIO_MS; Depurar::linha("BLOQUEADA por %lu s", (unsigned long)(TEMPO_BLOQUEIO_MS / 1000)); }
  }
}

static void executar(const Cmd& c, uint32_t agora) {
  cont.comandos++;
  switch (c.tipo) {
    case CMD_ABRIR:
      if (cad) { falhar_cadastro(agora, "abrir cancelou o cadastro"); }
      tent.ativa = false; rejeicoes = 0;
      destrancar(agora);
      evento(c.origem, RES_ACEITO, 0, false, 0);
      break;
    case CMD_CADASTRAR:
      if (est != EST_TRANCADA || cad) { evento(c.origem, RES_REJEITADO, 0, false, 0); break; }
      Depurar::sempre("#RES r=cadastro_iniciado");
      cad = true; cad_origem = c.origem; cad_exec = 0; cad_npicos = 0; cad_expira_ms = agora + EXPIRA_CADASTRO_MS;
      tent.ativa = false;
      Depurar::linha("CADASTRO iniciado: bata o ritmo %d vezes (4 a 16 batidas), 1,5 s de silencio entre as execucoes", EXECUCOES_CADASTRO);
      break;
    case CMD_TENTATIVA:
      cont.comandos--;                                          // nao e comando: e uma tentativa do sensor externo
      if (est == EST_ABERTA || Trava::ocupada(agora)) { Depurar::sempre("#RES r=ignorado motivo=trava_em_movimento"); break; }
      memset(&tent, 0, sizeof(tent));
      tent.n = c.n;
      for (int i = 0; i < c.n; i++) { tent.inicio[i] = c.inicios[i]; tent.pico[i] = 1.0f; }   // sem amplitude: o piso nao e usado
      finalizar_tentativa(agora);
      break;
    case CMD_APAGAR:
      Armazenamento::apagar_padrao(); pad = Padrao(); det.definir_piso(piso_vigente());
      break;
  }
}

static void ao_receber_inicio(uint32_t inicio, uint32_t agora) {
  cont.onsets++;
  Depurar::linha("ONSET idx=%lu e=%.1f a=%.1f b=%.2f piso=%.1f", (unsigned long)inicio, (double)det.envoltoria(), det.a(), det.b(), det.piso());
  if (est == EST_ABERTA || Trava::ocupada(agora)) return;      // movimento da trava: ignora (vibracao propria)
  if (!tent.ativa) { memset(&tent, 0, sizeof(tent)); tent.ativa = true; }
  if (tent.n < BATIDAS_MAX) {
    tent.inicio[tent.n] = inicio;
    tent.pico[tent.n] = det.envoltoria();
    tent.n++;
    tent.ultimo_idx = idx;
  }
}

void amostra(uint16_t raw, int64_t) {
  idx++;
  const uint32_t agora = millis();
  uint32_t inicio = 0;
#if SENSOR_EXTERNO
  (void)raw; const bool ini = false; const float e = 0;        // o detector roda fora da placa (comando b do console)
#else
  const bool ini = det.processar(raw, idx, &inicio);
  const float e = det.envoltoria();
#endif

  // telemetria
  if (e > tel_pico) tel_pico = e;
  tel_soma += e; tel_n++;
  if (tel_pedido) {
    tel_pico_out = (uint32_t)(tel_pico + 0.5f);
    tel_fundo_out = tel_n ? (float)(tel_soma / tel_n) : 0.0f;
    tel_pico = 0; tel_soma = 0; tel_n = 0;
    tel_pedido = false; tel_pronta = true;
  }

  if (uxQueueMessagesWaiting(fila_cmd)) { Cmd c; while (xQueueReceive(fila_cmd, &c, 0) == pdTRUE) executar(c, agora); }
  Trava::atualizar(agora);

  // transicoes por tempo
  if (est == EST_ABERTA && !Trava::aberta()) { est = EST_TRANCADA; }
  if (est == EST_BLOQUEADA && (int32_t)(agora - bloq_fim_ms) >= 0) { est = EST_TRANCADA; rejeicoes = 0; }
  if (cad && (int32_t)(agora - cad_expira_ms) >= 0) falhar_cadastro(agora, "expirou (60 s)");

  if (ini) ao_receber_inicio(inicio, agora);
  if (tent.ativa) {
    if (tent.n > 0 && (idx - tent.inicio[tent.n - 1]) < (uint32_t)N_PICO_JAN && e > tent.pico[tent.n - 1]) tent.pico[tent.n - 1] = e;
    const uint32_t sem_batida = idx - tent.ultimo_idx;
    if (sem_batida > (uint32_t)N_FIM_TENT || (tent.n >= BATIDAS_MAX && sem_batida > (uint32_t)N_PICO_JAN)) finalizar_tentativa(agora);
  }
}

void imprimir_estado(Print& p) {
  p.printf("#ESTADO porta=%s estado=%s cadastro=%s(%u/%d)\n", ID_PORTA, nome_estado(est), cad ? "sim" : "nao", (unsigned)cad_exec, EXECUCOES_CADASTRO);
  if (pad.valido) {
    p.printf("padrao k=%u intervalos=", (unsigned)pad.k);
    for (int i = 0; i < pad.k - 1; i++) p.printf("%.4f%s", (double)pad.p[i], i + 1 < pad.k - 1 ? "," : "");
    p.printf("\n");
  } else p.println("padrao: nao cadastrado");
  p.printf("piso theta=%.2f delta=%.3f rho=%.1f faixa=%.0f-%.0f Hz fs=%lu Hz  rejeicoes seguidas=%d\n", det.piso(), DELTA, RAZAO_RHO,
           (double)FAIXA_FILTRO_LO_HZ, (double)FAIXA_FILTRO_HI_HZ, (unsigned long)FS_HZ, rejeicoes);
  p.printf("onsets=%lu tentativas=%lu aceitas=%lu rejeitadas=%lu bloqueadas=%lu sem_padrao=%lu cadastros=%lu comandos=%lu\n",
           (unsigned long)cont.onsets, (unsigned long)cont.tentativas, (unsigned long)cont.aceitas, (unsigned long)cont.rejeitadas,
           (unsigned long)cont.bloqueadas, (unsigned long)cont.sem_padrao, (unsigned long)cont.cadastros, (unsigned long)cont.comandos);
}
}  // namespace Nucleo

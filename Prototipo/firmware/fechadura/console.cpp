#include "console.h"
#include <stdio.h>
#include <stdlib.h>
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "amostragem.h"
#include "autoteste.h"
#include "captura.h"
#include "metricas.h"
#include "nucleo.h"
#include "rede.h"
#include "eventos.h"

namespace Console {

static void ajuda(Print& p) {
  p.println("#AJUDA  s=estado  g=cadastrar  a=abrir  d=depuracao(liga/desliga)  c=captura  z=apagar padrao  ?=ajuda");
  p.println("        extensoes: t=autoteste  m=relatorio de tempos  M=zera contadores  r=rede  b <ms...>=batidas do sensor externo  q <n>=avanca a sequencia dos eventos");
}

void iniciar() {
  Serial.begin(SERIAL_BAUD);
  Serial.setTimeout(30000);
}

void relatorio(Print& p) {
  Metricas::imprimir(p);
  const AmostragemStats s = Amostragem::stats();
  p.printf("#AMOSTRAGEM backend=%s fs_pedida=%lu Hz fs_efetiva=%.3f Hz amostras=%lu perdidas=%lu leituras_com_erro=%lu\n",
           s.continuo ? "analogContinuous" : "analogRead+temporizador", (unsigned long)s.fs_pedida, s.fs_efetiva_milihz / 1000.0,
           (unsigned long)s.amostras, (unsigned long)s.perdidas, (unsigned long)s.leituras_erro);
  if (s.amostras > 1) {
    const double n = (double)(s.amostras - 1);
    if (!s.continuo) p.printf("  latencia interrupcao->tarefa: min=%ld media=%.1f max=%ld us\n", (long)s.lat_min_us, (double)s.lat_soma_us / s.amostras, (long)s.lat_max_us);
    p.printf("  erro do intervalo entre leituras (intervalo - periodo): min=%ld media=%.2f max=%ld us\n", (long)s.erro_min_us, (double)s.erro_soma_us / n, (long)s.erro_max_us);
  }
  p.printf("#MEMORIA heap livre=%lu B  minimo=%lu B  maior bloco=%lu B\n", (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap(),
           (unsigned long)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
  p.printf("#PILHA livre minima: amostragem=%lu B  rede=%lu B  laco=%lu B\n", (unsigned long)Amostragem::pilha_minima(), (unsigned long)Rede::pilha_minima(),
           (unsigned long)(uxTaskGetStackHighWaterMark(nullptr) * sizeof(StackType_t)));
  p.printf("#DEPURACAO mensagens descartadas=%lu\n", (unsigned long)Depurar::perdidas());
}

static void captura() {
  Serial.println("#CAPTURA envie: <fs> <canais> <segundos>   (ex.: 4000 1 30)");
  String l = Serial.readStringUntil('\n');
  unsigned long fs = 0, ch = 0, seg = 0;
  if (sscanf(l.c_str(), "%lu %lu %lu", &fs, &ch, &seg) != 3) { Serial.println("#ERRO captura: esperado tres numeros"); return; }
  Captura::executar(Serial, fs, ch, seg);
}

// b <t1> <t2> ... <tn>\n : inicios das batidas em ms, crescentes (sensor externo)
static void batidas() {
  String l = Serial.readStringUntil('\n');
  uint32_t ini[BATIDAS_MAX]; uint8_t n = 0;
  const char* p = l.c_str();
  while (*p && n < BATIDAS_MAX) {
    while (*p == ' ' || *p == '\r') p++;
    if (!*p) break;
    char* fim = nullptr;
    const unsigned long v = strtoul(p, &fim, 10);
    if (fim == p) { Serial.println("#RES r=erro motivo=linha_invalida"); return; }
    ini[n++] = (uint32_t)v; p = fim;
  }
  if (n < 2 || !Nucleo::tentativa_externa(ini, n)) Serial.println("#RES r=erro motivo=poucas_batidas_ou_fila_cheia");
}

// q <n> : o proximo evento sai com s = n + 1 (so aumenta)
static void sequencia() {
  const unsigned long v = strtoul(Serial.readStringUntil('\n').c_str(), nullptr, 10);
  Serial.printf("#RES r=%s s=%lu\n", Eventos::avancar_seq((uint32_t)v) ? "seq_avancada" : "seq_mantida", (unsigned long)Eventos::ultimo_seq());
}

static void tratar(char c) {
  switch (c) {
    case 's': Nucleo::imprimir_estado(Serial); Rede::imprimir(Serial);
              Serial.printf("heap livre=%lu B  uptime=%lu s  depuracao=%s\n", (unsigned long)ESP.getFreeHeap(), (unsigned long)(millis() / 1000), Depurar::ativo ? "ligada" : "desligada");
              break;
    case 'g': Serial.println(Nucleo::comando(Nucleo::CMD_CADASTRAR, ORIG_SERIAL) ? "#cadastro pedido: bata o ritmo 3 vezes (4 a 16 batidas), 1,5 s de silencio entre as execucoes; expira em 60 s" : "#fila de comandos cheia");
              break;
    case 'a': Serial.println(Nucleo::comando(Nucleo::CMD_ABRIR, ORIG_SERIAL) ? "#abrir pedido" : "#fila de comandos cheia"); break;
    case 'd': Depurar::ativo = !Depurar::ativo; Serial.printf("#depuracao %s\n", Depurar::ativo ? "LIGADA (cada inicio, distancia e margem)" : "desligada"); relatorio(Serial); break;
    case 'c': captura(); break;
    case 'b': batidas(); break;
    case 'q': sequencia(); break;
    case 'z': Nucleo::comando(Nucleo::CMD_APAGAR, ORIG_SERIAL); Serial.println("#padrao apagado"); break;
    case 't': Autoteste::executar(Serial); break;
    case 'm': relatorio(Serial); break;
    case 'M': Metricas::zerar(); Amostragem::zerar_stats(); Serial.println("#contadores zerados"); break;
    case 'r': Rede::imprimir(Serial); break;
    case '?': ajuda(Serial); break;
    case '\r': case '\n': case ' ': break;
    default: Serial.printf("#comando desconhecido '%c' (? = ajuda)\n", c);
  }
}

void atender() {
  while (Serial.available()) tratar((char)Serial.read());
  Depurar::esvaziar(Serial);
}
}  // namespace Console

#include "captura.h"
#include <string.h>
#include "amostragem.h"
#include "nucleo.h"
#include "rede.h"

namespace Captura {

static const uint32_t TAM_ANEL = 8192;                 // amostras (16 bits): ~8 s a 1 kHz, ~2 s a 4 kHz
static uint16_t anel[TAM_ANEL];
static volatile uint32_t cab = 0, cauda = 0;           // produtor (tarefa de amostragem) e consumidor (laco principal)
static volatile uint32_t perdidas_anel = 0;
static volatile uint32_t total_alvo = 0, total_prod = 0;

static void cb_captura(uint16_t raw, int64_t) {
  if (total_prod >= total_alvo) return;
  const uint32_t prox = (cab + 1) % TAM_ANEL;
  if (prox == cauda) { perdidas_anel++; total_prod++; return; }      // anel cheio: o consumidor nao acompanhou
  anel[cab] = raw;
  cab = prox;
  total_prod++;
}

static void escrever_quadro(Stream& s, uint16_t contador, const uint16_t* a, uint8_t n) {
  uint8_t buf[2 + 2 + 1 + 64 * 2 + 1];
  int k = 0;
  buf[k++] = 0xA5; buf[k++] = 0x5A;
  const int ini = k;
  buf[k++] = contador & 0xFF; buf[k++] = contador >> 8;
  buf[k++] = n;
  for (int i = 0; i < n; i++) { buf[k++] = a[i] & 0xFF; buf[k++] = a[i] >> 8; }
  uint8_t x = 0;
  for (int i = ini; i < k; i++) x ^= buf[i];
  buf[k++] = x;
  s.write(buf, k);
}

bool executar(Stream& s, uint32_t fs, uint32_t canais, uint32_t segundos) {
  if (canais != 1) { s.println("#ERRO captura: esta placa tem um sensor so (canais=1)"); return false; }
  if (fs < 100 || fs > 20000 || 1000000u % fs != 0) { s.println("#ERRO captura: fs deve dividir 1000000 (ex.: 1000, 2000, 4000, 5000), entre 100 e 20000"); return false; }
  if (segundos < 1 || segundos > 3600) { s.println("#ERRO captura: segundos entre 1 e 3600"); return false; }

  Rede::pausar();                                      // Wi-Fi/MQTT desligados
  cab = cauda = 0; perdidas_anel = 0; total_prod = 0; total_alvo = fs * segundos;
  if (!Amostragem::iniciar(fs, &cb_captura)) {
    s.println("#ERRO captura: nao foi possivel iniciar a amostragem");
    Rede::retomar(); Nucleo::retomar();
    Amostragem::iniciar(FS_HZ, &Nucleo::amostra);
    return false;
  }
  s.printf("#CAPTURA v1 fs=%lu canais=%lu bits=12\n", (unsigned long)fs, (unsigned long)canais);
  s.flush();
  uint16_t contador = 0;
  uint32_t enviadas = 0;
  uint16_t lote[64];
  const uint32_t t_limite = millis() + segundos * 1000UL + 5000UL;
  while (enviadas + perdidas_anel < total_alvo || cab != cauda) {
    uint32_t disp = (cab + TAM_ANEL - cauda) % TAM_ANEL;
    const bool fim = total_prod >= total_alvo;
    if (disp >= 64 || (fim && disp > 0)) {
      const uint8_t n = disp >= 64 ? 64 : (uint8_t)disp;
      for (uint8_t i = 0; i < n; i++) { lote[i] = anel[cauda]; cauda = (cauda + 1) % TAM_ANEL; }
      escrever_quadro(s, contador++, lote, n);
      enviadas += n;
    } else {
      delay(1);
    }
    if ((int32_t)(millis() - t_limite) > 0) break;
  }
  Amostragem::parar();
  escrever_quadro(s, contador++, lote, 0);
  const AmostragemStats st = Amostragem::stats();
  s.printf("#FIM amostras=%lu perdidas=%lu\n", (unsigned long)enviadas, (unsigned long)(st.perdidas + perdidas_anel));
  s.flush();
  Nucleo::retomar();
  Amostragem::iniciar(FS_HZ, &Nucleo::amostra);
  Rede::retomar();
  return true;
}
}  // namespace Captura

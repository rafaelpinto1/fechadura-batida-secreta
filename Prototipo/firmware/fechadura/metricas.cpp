#include "metricas.h"
#include <stdarg.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"

namespace Metricas {
Estat e[M_NUM];
static const char* NOMES[M_NUM] = {"adc_leitura", "filtro", "deteccao", "amostra_total", "decisao", "assinatura", "nvs"};
const char* nome(Etapa t) { return NOMES[t]; }
void zerar() { for (auto& x : e) x.zerar(); }
void imprimir(Print& p) {
  const double mhz = (double)ESP.getCpuFreqMHz();
  p.printf("#METRICAS f_cpu=%.0f MHz (tempos em us; ciclos/MHz)\n", mhz);
  p.println("etapa            n          media_us    min_us     max_us");
  for (int i = 0; i < M_NUM; i++) {
    const Estat& s = e[i];
    if (!s.n) { p.printf("%-14s %8u          -         -          -\n", NOMES[i], 0u); continue; }
    p.printf("%-14s %8u  %12.3f  %8.3f  %9.3f\n", NOMES[i], (unsigned)s.n, (double)s.soma / s.n / mhz,
             (double)s.min / mhz, (double)s.max / mhz);
  }
}
}  // namespace Metricas

namespace Depurar {
volatile bool ativo = false;
static QueueHandle_t fila = nullptr;
static volatile uint32_t perd = 0;
struct Msg { char t[120]; };
void iniciar() { if (!fila) fila = xQueueCreate(32, sizeof(Msg)); }
void linha(const char* fmt, ...) {
  if (!ativo || !fila) return;
  Msg m;
  va_list ap; va_start(ap, fmt);
  vsnprintf(m.t, sizeof(m.t), fmt, ap);
  va_end(ap);
  if (xQueueSend(fila, &m, 0) != pdTRUE) perd++;
}
void sempre(const char* fmt, ...) {
  if (!fila) return;
  Msg m;
  va_list ap; va_start(ap, fmt);
  vsnprintf(m.t, sizeof(m.t), fmt, ap);
  va_end(ap);
  if (xQueueSend(fila, &m, 0) != pdTRUE) perd++;
}
void esvaziar(Print& p) {
  if (!fila) return;
  Msg m;
  while (xQueueReceive(fila, &m, 0) == pdTRUE) p.println(m.t);
}
uint32_t perdidas() { return perd; }
}  // namespace Depurar

#include "amostragem.h"
#include <Arduino.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "parametros.h"
#include "metricas.h"

namespace Amostragem {

static TaskHandle_t tarefa = nullptr;
static hw_timer_t* timer = nullptr;
static volatile AmostraCb cb_ = nullptr;
static volatile bool rodando = false;
static uint32_t fs_ = 0, periodo_us = 0;
static bool continuo_ = false;

static volatile uint32_t ticks_isr = 0;
static uint32_t ticks_vistos = 0;
static volatile int64_t t_isr_us = 0;
static AmostragemStats st;

static void IRAM_ATTR isr() {
  ticks_isr = ticks_isr + 1;
  t_isr_us = esp_timer_get_time();
  BaseType_t acordou = pdFALSE;
  vTaskNotifyGiveFromISR(tarefa, &acordou);
  if (acordou) portYIELD_FROM_ISR();
}

static void ruido_cb() {}

static uint16_t ler_oneshot() {
#if SENSOR_EXTERNO
  return 0;                                                  // sem sensor na placa: a tarefa so marca o tempo do nucleo
#endif
  uint32_t soma = 0;
  for (int i = 0; i < AMOSTRAS_POR_TICK; i++) soma += analogRead(PINO_SENSOR);
  return (uint16_t)(soma / AMOSTRAS_POR_TICK);
}

static bool iniciar_continuo(uint32_t fs) {
#if AMOSTRAGEM_CONTINUA
  const uint32_t conv = 16;     // 16 conversoes x 4 bytes = 64 bytes = alinhamento de DMA da P4 (L2)
  if (fs * conv > 83333 || fs * conv < 611) return false;
  const uint8_t pinos[1] = {(uint8_t)PINO_SENSOR};
  analogContinuousSetAtten(ADC_11db);
  analogContinuousSetWidth(12);
  if (!analogContinuous(pinos, 1, conv, fs * conv, &ruido_cb)) return false;
  if (!analogContinuousStart()) { analogContinuousDeinit(); return false; }
  return true;
#else
  (void)fs; return false;
#endif
}

static void tarefa_amostragem(void*) {
  int64_t t_ant = 0; bool tem_ant = false;
  for (;;) {
    uint16_t raw = 0;
    int64_t t_leitura;
    if (continuo_) {
#if AMOSTRAGEM_CONTINUA
      if (!rodando) { vTaskDelay(pdMS_TO_TICKS(10)); tem_ant = false; continue; }
      adc_continuous_result_t* r = nullptr;
      MET_INICIO();
      const bool ok = analogContinuousRead(&r, 20);
      MET_FIM(M_ADC);
      t_leitura = esp_timer_get_time();
      if (!ok || !r) { st.leituras_erro++; continue; }
      raw = (uint16_t)r[0].avg_read_raw;
      if (tem_ant) {                                          // perdas: intervalo bem maior que o periodo
        const int64_t dt = t_leitura - t_ant;
        const int64_t k = (dt + (int64_t)periodo_us / 2) / (int64_t)periodo_us;
        if (k > 1) st.perdidas += (uint32_t)(k - 1);
        const int32_t err = (int32_t)(dt - (int64_t)periodo_us);
        if (err < st.erro_min_us) st.erro_min_us = err;
        if (err > st.erro_max_us) st.erro_max_us = err;
        st.erro_soma_us += err;
      }
#endif
    } else {
      ulTaskNotifyTake(pdTRUE, portMAX_DELAY);                // acorda a cada tick (conta ticks acumulados)
      if (!rodando) { tem_ant = false; ticks_vistos = ticks_isr; continue; }
      const uint32_t agora_ticks = ticks_isr;
      const uint32_t novos = agora_ticks - ticks_vistos;
      ticks_vistos = agora_ticks;
      if (novos > 1) st.perdidas += novos - 1;                // ticks sem leitura
      const int64_t acordou = esp_timer_get_time();
      const int32_t lat = (int32_t)(acordou - t_isr_us);
      MET_INICIO();
      raw = ler_oneshot();
      MET_FIM(M_ADC);
      t_leitura = esp_timer_get_time();
      if (lat < st.lat_min_us) st.lat_min_us = lat;
      if (lat > st.lat_max_us) st.lat_max_us = lat;
      st.lat_soma_us += (uint32_t)lat;
      if (tem_ant) {
        const int32_t err = (int32_t)((t_leitura - t_ant) - (int64_t)periodo_us);   // inclui o tempo da leitura em si
        if (err < st.erro_min_us) st.erro_min_us = err;
        if (err > st.erro_max_us) st.erro_max_us = err;
        st.erro_soma_us += err;
      }
    }
    t_ant = t_leitura; tem_ant = true;
    st.amostras++;
    AmostraCb f = cb_;
    if (f) {
      MET_INICIO();
      f(raw, t_leitura);
      MET_FIM(M_AMOSTRA_TOTAL);
    }
  }
}

void zerar_stats() {
  st.amostras = 0; st.perdidas = 0;
  st.lat_min_us = 0x7FFFFFFF; st.lat_max_us = 0; st.lat_soma_us = 0;
  st.erro_min_us = 0x7FFFFFFF; st.erro_max_us = -0x7FFFFFFF; st.erro_soma_us = 0;
  st.leituras_erro = 0;
}

bool iniciar(uint32_t fs, AmostraCb cb) {
  if (fs == 0 || 1000000u % fs != 0) return false;           // periodo inteiro em us (sem erro de arredondamento do alarme)
  parar();
  fs_ = fs; periodo_us = 1000000u / fs;
  cb_ = cb;
  st.fs_pedida = fs; st.continuo = false;
  zerar_stats();
#if !SENSOR_EXTERNO
  analogReadResolution(12);
  analogSetPinAttenuation(PINO_SENSOR, ADC_11db);
#endif
  continuo_ = iniciar_continuo(fs);
  st.continuo = continuo_;
  if (!tarefa) {
    xTaskCreatePinnedToCore(tarefa_amostragem, "amostra", 6144, nullptr, configMAX_PRIORITIES - 2, &tarefa, 1);
  }
  ticks_isr = 0; ticks_vistos = 0;
  rodando = true;
  if (!continuo_) {
    timer = timerBegin(1000000);                             // 1 MHz
    timerAttachInterrupt(timer, &isr);
    timerAlarm(timer, periodo_us, true, 0);
  }
  return true;
}

void parar() {
  rodando = false;
  if (timer) { timerEnd(timer); timer = nullptr; }
  if (continuo_) {
#if AMOSTRAGEM_CONTINUA
    analogContinuousStop(); analogContinuousDeinit();
#endif
    continuo_ = false;
  }
}

void definir_cb(AmostraCb cb) { cb_ = cb; }
bool continuo_ativo() { return continuo_; }
uint32_t pilha_minima() { return tarefa ? uxTaskGetStackHighWaterMark(tarefa) * sizeof(StackType_t) : 0; }

AmostragemStats stats() {
  AmostragemStats s = st;
  s.fs_pedida = fs_;
  s.fs_efetiva_milihz = 0;
  if (st.amostras > 1) {
    const double per = (double)periodo_us + (double)st.erro_soma_us / (double)(st.amostras - 1);
    if (per > 0) s.fs_efetiva_milihz = (uint32_t)(1e9 / per);
  }
  return s;
}
}  // namespace Amostragem

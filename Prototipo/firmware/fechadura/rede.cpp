#include "rede.h"
#include <WiFi.h>
#include <time.h>
#include <string.h>
#include "esp_sntp.h"
#include "mqtt_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "parametros.h"
#include "assinatura.h"
#include "armazenamento.h"
#include "eventos.h"
#include "nucleo.h"
#include "amostragem.h"
#include "metricas.h"
#if REDE_USAR_ETHERNET
#include <ETH.h>
#endif

namespace Rede {

static const char* const T_PREFIXO = "casa/porta/" ID_PORTA "/";
static char T_EVENTO[64], T_ESTADO[64], T_TELEM[64], T_COMANDO[64];
static uint8_t chave_[32];
static bool chave_ok = false, cfg_ok = false;

static volatile bool pausa_pedida = false, pausada = false;
static volatile bool mqtt_conectado = false, mqtt_caiu = false, boot_pend = false;
static esp_mqtt_client_handle_t cli = nullptr;
static bool cli_iniciado = false;
static TaskHandle_t h_tarefa = nullptr;
static volatile bool relogio_sinc = false;
static uint32_t ultimo_seq_cmd = 0;
static uint32_t ultimo_cmd_invalido_ms = 0; static bool houve_cmd_invalido = false;

static uint32_t publicadas = 0, falhas_pub = 0, cmd_ok = 0, msg_grandes = 0;
static uint32_t cmd_rej[6] = {};
static uint32_t telem_perdidas_ant = 0;
static uint32_t conexoes_mqtt = 0;

bool config_ok(String* m) {
  uint8_t k[32];
  if (!Assinatura::hex_para_bytes(CHAVE_HMAC_HEX, 32, k)) { if (m) *m = "CHAVE_HMAC_HEX precisa de 64 caracteres hexadecimais"; return false; }
  bool zeros = true; for (int i = 0; i < 32; i++) if (k[i]) zeros = false;
  if (zeros) { if (m) *m = "CHAVE_HMAC_HEX esta com zeros (nao configurada)"; return false; }
  if (strncmp(MQTT_SERVIDOR, "COLOQUE", 7) == 0) { if (m) *m = "MQTT_SERVIDOR nao configurado"; return false; }
  if (strstr(CERT_CA_PEM, "COLE_AQUI") != nullptr) { if (m) *m = "CERT_CA_PEM nao configurado"; return false; }
  if (!REDE_USAR_ETHERNET && strncmp(WIFI_SSID, "COLOQUE", 7) == 0) { if (m) *m = "WIFI_SSID nao configurado"; return false; }
  return true;
}
uint32_t pilha_minima() { return h_tarefa ? uxTaskGetStackHighWaterMark(h_tarefa) * sizeof(StackType_t) : 0; }
bool chave(uint8_t out[32]) { if (!chave_ok) return false; memcpy(out, chave_, 32); return true; }
uint32_t ultimo_seq_comando() { return ultimo_seq_cmd; }

int64_t relogio_unix() {
  if (!relogio_sinc) {
    if (esp_sntp_get_sync_status() == SNTP_SYNC_STATUS_COMPLETED) relogio_sinc = true;
    else return -1;
  }
  return (int64_t)time(nullptr);
}

// ---- comandos recebidos --------------------------------------------------------------------------------------------------
static uint8_t tratar_comando(const uint8_t* msg, size_t n, int64_t agora, uint32_t ultimo) {
  Assinatura::Comando c;
  const Assinatura::Motivo mot = Assinatura::verificar_comando(msg, n, chave_, 32, ID_PORTA, agora, ultimo, &c);
  if (mot == Assinatura::OK) {
    ultimo_seq_cmd = c.s;
    Armazenamento::gravar_seq_comando(c.s);
    cmd_ok++;
    Nucleo::comando(c.c == Assinatura::CMD_ABRIR ? Nucleo::CMD_ABRIR : Nucleo::CMD_CADASTRAR, ORIG_PAINEL);
    Depurar::linha("CMD ok s=%lu c=%s u=%s", (unsigned long)c.s, c.c == Assinatura::CMD_ABRIR ? "abrir" : "cadastrar", c.u);
  } else {
    cmd_rej[mot]++;
    Depurar::linha("CMD rejeitado: %s", Assinatura::nome(mot));
    const uint32_t agora_ms = millis();
    if (!houve_cmd_invalido || (uint32_t)(agora_ms - ultimo_cmd_invalido_ms) >= INTERVALO_CMD_INVALIDO_MS) {   // no maximo 1 a cada 10 s
      houve_cmd_invalido = true; ultimo_cmd_invalido_ms = agora_ms;
      Eventos::criar(ORIG_PAINEL, RES_REJEITADO, 0, false, 0);
    }
  }
  return mot;
}
// ---- MQTT ------------------------------------------------------------------------------------------------------------------
static void mqtt_evt(void*, esp_event_base_t, int32_t id, void* dados) {
  esp_mqtt_event_handle_t ev = (esp_mqtt_event_handle_t)dados;
  switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED: mqtt_conectado = true; mqtt_caiu = false; boot_pend = true; conexoes_mqtt++; break;
    case MQTT_EVENT_DISCONNECTED: mqtt_conectado = false; mqtt_caiu = true; break;
    case MQTT_EVENT_ERROR: if (!mqtt_conectado) mqtt_caiu = true; break;
    case MQTT_EVENT_DATA: {
      if (ev->topic_len == (int)strlen(T_COMANDO) && memcmp(ev->topic, T_COMANDO, ev->topic_len) == 0) {
        if (ev->current_data_offset == 0 && ev->data_len == ev->total_data_len)
          tratar_comando((const uint8_t*)ev->data, (size_t)ev->data_len, relogio_unix(), ultimo_seq_cmd);
        else msg_grandes++;                              // mensagem fragmentada: maior que o buffer, nao e legitima
      }
      break;
    }
    default: break;
  }
}

static bool criar_cliente() {
  static esp_mqtt_client_config_t cfg;
  memset(&cfg, 0, sizeof(cfg));
  cfg.broker.address.hostname = MQTT_SERVIDOR;
  cfg.broker.address.transport = MQTT_TRANSPORT_OVER_SSL;
  cfg.broker.address.port = MQTT_PORTA;
  cfg.broker.verification.certificate = CERT_CA_PEM;
  cfg.broker.verification.certificate_len = strlen(CERT_CA_PEM) + 1;
  cfg.credentials.username = MQTT_USUARIO;
  cfg.credentials.client_id = ID_PORTA;
  cfg.credentials.authentication.password = MQTT_SENHA;
  cfg.session.keepalive = KEEPALIVE_S;
  cfg.session.disable_clean_session = false;
  cfg.session.protocol_ver = MQTT_PROTOCOL_V_3_1_1;
  cfg.session.last_will.topic = T_ESTADO;
  cfg.session.last_will.msg = "offline";
  cfg.session.last_will.msg_len = 7;
  cfg.session.last_will.qos = 1;
  cfg.session.last_will.retain = 1;
  cfg.network.disable_auto_reconnect = true;           // a espera crescente e nossa
  cfg.buffer.size = 1024;
  cfg.buffer.out_size = 1024;
  cfg.task.priority = 5;
  cfg.task.stack_size = 8192;
  cli = esp_mqtt_client_init(&cfg);
  if (!cli) return false;
  esp_mqtt_client_register_event(cli, MQTT_EVENT_ANY, mqtt_evt, nullptr);
  return true;
}

// ---- enlace ----------------------------------------------------------------------------------------------------------------
static bool enlace_ativo() {
#if REDE_USAR_ETHERNET
  return ETH.linkUp() && ETH.hasIP();
#else
  return WiFi.status() == WL_CONNECTED;
#endif
}

static void parar_tudo() {
  if (cli && cli_iniciado) { esp_mqtt_client_stop(cli); cli_iniciado = false; }
  mqtt_conectado = false; mqtt_caiu = false;
#if !REDE_USAR_ETHERNET
  WiFi.disconnect(true, false);
  WiFi.mode(WIFI_OFF);
#endif
}

static void publicar_estado() {
  const char* t = Nucleo::nome_estado(Nucleo::estado());
  if (esp_mqtt_client_publish(cli, T_ESTADO, t, 0, 1, 1) >= 0) publicadas++; else falhas_pub++;
}

static void publicar_telemetria(int64_t agora) {
  Nucleo::telemetria_pedir();
  uint32_t pico = 0; float fundo = 0;
  for (int i = 0; i < 20 && !Nucleo::telemetria_ler(&pico, &fundo); i++) vTaskDelay(pdMS_TO_TICKS(5));
  const AmostragemStats st = Amostragem::stats();
  const uint32_t perd = st.perdidas - telem_perdidas_ant; telem_perdidas_ant = st.perdidas;
  if (agora < 0 || !mqtt_conectado) return;
  int rssi = 0;
#if !REDE_USAR_ETHERNET
  rssi = WiFi.RSSI();
#endif
  char b[200];
  const int n = snprintf(b, sizeof(b), "{\"v\":1,\"d\":\"%s\",\"t\":%lld,\"up\":%lu,\"pico\":%lu,\"fundo\":%.1f,\"rssi\":%d,\"heap\":%lu,\"fila\":%lu,\"perdidas\":%lu}",
                         ID_PORTA, (long long)agora, (unsigned long)(millis() / 1000), (unsigned long)pico, (double)fundo, rssi,
                         (unsigned long)ESP.getFreeHeap(), (unsigned long)Eventos::tamanho(), (unsigned long)perd);
  if (n > 0 && n < (int)sizeof(b)) {
    if (esp_mqtt_client_publish(cli, T_TELEM, b, n, 0, 0) >= 0) publicadas++; else falhas_pub++;
  }
}

static void tarefa_rede(void*) {
  uint32_t espera_enlace_s = 1, prox_enlace = 0; bool tentando = false; uint32_t ini_tent = 0; bool enlace_antes = false;
  uint32_t espera_mqtt_s = 1, prox_mqtt = 0;
  bool ntp_iniciado = false;
  EstadoPorta estado_pub = EST_TRANCADA;
  uint32_t prox_telem = millis() + INTERVALO_TELEM_MS;
  bool hosted_ok = true; (void)hosted_ok;

#if REDE_USAR_ETHERNET
  ETH.begin(ETH_PHY_TIPO, ETH_PHY_ENDERECO, ETH_PINO_MDC, ETH_PINO_MDIO, ETH_PINO_POWER, ETH_CLK_MODE);
#endif

  for (;;) {
    if (pausa_pedida) {
      if (!pausada) { parar_tudo(); pausada = true; tentando = false; enlace_antes = false; }
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (pausada) { pausada = false; espera_enlace_s = 1; prox_enlace = millis(); }
    const uint32_t agora_ms = millis();

    // 1. enlace, com espera crescente
    const bool up = enlace_ativo();
    if (up) {
      if (!enlace_antes) { espera_enlace_s = 1; tentando = false; }
    } else {
      if (enlace_antes) { espera_enlace_s = 1; prox_enlace = agora_ms + 1000; tentando = false; mqtt_conectado = false; }
#if !REDE_USAR_ETHERNET
      if (tentando && (uint32_t)(agora_ms - ini_tent) > 15000) {            // tentativa sem sucesso
        WiFi.disconnect(false, false); tentando = false;
        prox_enlace = agora_ms + espera_enlace_s * 1000UL;
        espera_enlace_s = espera_enlace_s * 2 > RECONEXAO_MAX_S ? RECONEXAO_MAX_S : espera_enlace_s * 2;
      }
      if (!tentando && (int32_t)(agora_ms - prox_enlace) >= 0) {
        WiFi.mode(WIFI_STA);
        WiFi.begin(WIFI_SSID, WIFI_SENHA);
        tentando = true; ini_tent = agora_ms;
      }
#endif
    }
    enlace_antes = up;

    // 2. relogio por NTP
    if (up && !ntp_iniciado) { configTime(0, 0, NTP_SERVIDOR_1, NTP_SERVIDOR_2); ntp_iniciado = true; }
    const int64_t agora_unix = up ? relogio_unix() : relogio_unix();

    // 3. MQTT, so com enlace e relogio (a validade do certificado depende do relogio)
    if (up && agora_unix > 0) {
      if (!cli && !criar_cliente()) { vTaskDelay(pdMS_TO_TICKS(1000)); continue; }
      if (!cli_iniciado) { esp_mqtt_client_start(cli); cli_iniciado = true; prox_mqtt = agora_ms; }
      if (mqtt_caiu && (int32_t)(agora_ms - prox_mqtt) >= 0) {
        esp_mqtt_client_reconnect(cli);
        mqtt_caiu = false;                                                    // um erro novo volta a pedir
        prox_mqtt = agora_ms + espera_mqtt_s * 1000UL;
        espera_mqtt_s = espera_mqtt_s * 2 > RECONEXAO_MAX_S ? RECONEXAO_MAX_S : espera_mqtt_s * 2;
      }
    }

    if (mqtt_conectado) {
      if (boot_pend) {
        espera_mqtt_s = 1;
        publicar_estado(); estado_pub = Nucleo::estado();
        if (esp_mqtt_client_subscribe(cli, T_COMANDO, 1) >= 0) boot_pend = false;
      }
      // eventos em ordem; um nao sai da fila se a publicacao falhar
      for (int i = 0; i < 4 && agora_unix > 0; i++) {
        EventoPend ev;
        if (!Eventos::espiar(&ev)) break;
        static char msg[TAMANHO_MAX_MSG + 8];
        const size_t n = Eventos::montar_mensagem(ev, chave_, 32, ID_PORTA, agora_unix, esp_timer_get_time(), msg, sizeof(msg));
        if (!n) { Eventos::remover_primeiro(); continue; }
        if (esp_mqtt_client_publish(cli, T_EVENTO, msg, (int)n, 1, 0) < 0) { falhas_pub++; break; }
        publicadas++;
        Eventos::remover_primeiro();
      }
      const EstadoPorta e = Nucleo::estado();
      if (e != estado_pub) { publicar_estado(); estado_pub = e; }
    }

    if ((int32_t)(agora_ms - prox_telem) >= 0) {
      prox_telem = agora_ms + INTERVALO_TELEM_MS;
      publicar_telemetria(agora_unix);
    }
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

void pausar() {
  if (!cfg_ok) return;
  pausa_pedida = true;
  for (int i = 0; i < 100 && !pausada; i++) delay(100);
}
void retomar() { pausa_pedida = false; }

void iniciar() {
  snprintf(T_EVENTO, sizeof(T_EVENTO), "%sevento", T_PREFIXO);
  snprintf(T_ESTADO, sizeof(T_ESTADO), "%sestado", T_PREFIXO);
  snprintf(T_TELEM, sizeof(T_TELEM), "%stelemetria", T_PREFIXO);
  snprintf(T_COMANDO, sizeof(T_COMANDO), "%scomando", T_PREFIXO);
  chave_ok = Assinatura::hex_para_bytes(CHAVE_HMAC_HEX, 32, chave_);
  ultimo_seq_cmd = Armazenamento::ler_seq_comando();
  cfg_ok = config_ok(nullptr);
  if (!cfg_ok) return;                                   // sem config valida: so a decisao local funciona
#ifdef HOSTED_PINOS_PERSONALIZADOS
  WiFi.setPins(HOSTED_PINOS_PERSONALIZADOS);
#endif
  xTaskCreatePinnedToCore(tarefa_rede, "rede", 10240, nullptr, 3, &h_tarefa, 0);
}

void imprimir(Print& p) {
  String m; const bool ok = config_ok(&m);
  p.printf("#REDE config=%s%s%s\n", ok ? "ok" : "INCOMPLETA: ", ok ? "" : m.c_str(), "");
  p.printf("meio=%s enlace=%s relogio=%s mqtt=%s pausada=%s\n", REDE_USAR_ETHERNET ? "ethernet" : "wifi", enlace_ativo() ? "ativo" : "inativo",
           relogio_sinc ? "sincronizado" : "nao", mqtt_conectado ? "conectado" : "desconectado", pausada ? "sim" : "nao");
  p.printf("publicadas=%lu falhas_publicacao=%lu conexoes_mqtt=%lu fila=%lu descartados=%lu ultimo_seq_evento=%lu\n", (unsigned long)publicadas,
           (unsigned long)falhas_pub, (unsigned long)conexoes_mqtt, (unsigned long)Eventos::tamanho(), (unsigned long)Eventos::descartados(),
           (unsigned long)Eventos::ultimo_seq());
  p.printf("comandos aceitos=%lu rejeitados: formato=%lu mac=%lu json=%lu janela=%lu repeticao=%lu  ultimo_seq_cmd=%lu fragmentados=%lu\n",
           (unsigned long)cmd_ok, (unsigned long)cmd_rej[1], (unsigned long)cmd_rej[2], (unsigned long)cmd_rej[3], (unsigned long)cmd_rej[4],
           (unsigned long)cmd_rej[5], (unsigned long)ultimo_seq_cmd, (unsigned long)msg_grandes);
}
}  // namespace Rede

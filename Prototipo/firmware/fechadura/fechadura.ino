// fechadura.ino -- firmware da fechadura por batida secreta (ESP32-P4, placa Guition JC-ESP32P4-M3-DEV).
// Contrato: ../../PROTOCOLO.md. Detalhes de escolhas, limites e riscos: LEIAME.md desta pasta.
//
// Tarefas:  amostra (nucleo 1, prioridade alta): ADC -> filtro -> deteccao -> decisao -> trava -> eventos
//           rede    (nucleo 0): enlace, NTP, MQTT/TLS, publicacao da fila, telemetria
//           laco principal (loopTask): console serial e mensagens de depuracao
// Um modulo por responsabilidade: amostragem, filtro, deteccao, decisao, armazenamento, trava, assinatura, eventos, nucleo,
// rede, captura, console, autoteste, metricas.
#include <Arduino.h>
#include "config.h"
#include "parametros.h"
#include "amostragem.h"
#include "armazenamento.h"
#include "console.h"
#include "eventos.h"
#include "metricas.h"
#include "nucleo.h"
#include "rede.h"
#include "trava.h"

void setup() {
  Console::iniciar();
  delay(1200);                                   // deixa a ponte USB-serial abrir
  Serial.println();
  Serial.printf("#FECHADURA porta=%s chip=%s rev=%d f_cpu=%d MHz  contrato v%d\n", ID_PORTA, ESP.getChipModel(), ESP.getChipRevision(),
                ESP.getCpuFreqMHz(), 1);
  Depurar::iniciar();
  if (!Armazenamento::iniciar()) Serial.println("#AVISO: memoria nao volatil indisponivel (o padrao nao sera guardado)");
  Eventos::iniciar();
  Nucleo::iniciar();
  String motivo;
  if (!Rede::config_ok(&motivo)) Serial.printf("#AVISO: rede desligada: %s (a decisao local funciona; edite config.h)\n", motivo.c_str());
  Rede::iniciar();
  if (!Amostragem::iniciar(FS_HZ, &Nucleo::amostra)) Serial.println("#ERRO: amostragem nao iniciou");
#if SENSOR_EXTERNO
  Serial.println("#sensor externo: os inicios das batidas chegam pela serial (b <ms...>); ADC e detector desligados. Digite ? para ajuda.");
#else
  Serial.printf("#amostragem %lu Hz no GPIO %d (%s). Digite ? para ajuda.\n", (unsigned long)FS_HZ, PINO_SENSOR,
                Amostragem::continuo_ativo() ? "analogContinuous" : "analogRead + temporizador");
#endif
  Nucleo::imprimir_estado(Serial);
}

void loop() {
  Console::atender();
  Trava::pulso_manual();
  delay(SERVO_PULSO_MANUAL ? 1 : 5);
}

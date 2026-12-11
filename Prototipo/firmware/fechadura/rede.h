// rede.h -- rede em tarefa separada (nucleo 0): Wi-Fi (C6 via ESP-Hosted) ou Ethernet, NTP, MQTT 3.1.1 sobre TLS (8883) com
// verificacao do certificado pela CA propria. A amostragem e a decisao nunca esperam por esta tarefa.
//
// MQTT: biblioteca esp-mqtt do proprio core (esp_mqtt_client). O PubSubClient pedido NAO serve ao contrato: ele publica so em
// QoS 0 e o contrato exige QoS 1 em evento, estado e comando (e Last Will QoS 1 retido). O esp-mqtt faz QoS 1 com
// retransmissao (outbox), usa mbedtls para o TLS e ja vem no pacote (libmqtt.a), sem instalar nada.
// Ordem ao ligar (Secao 6.5): enlace -> NTP -> MQTT/TLS -> publica estado retido -> assina comando (QoS 1).
// Reconexao com espera crescente 1 s, 2, 4 ... ate 60 s, separada para o enlace e para o broker.
#pragma once
#include <Arduino.h>
#include <stdint.h>

namespace Rede {
  bool config_ok(String* motivo);              // chave, servidor e certificado preenchidos?
  void iniciar();                              // cria a tarefa (se a config estiver ok) e carrega o ultimo s de comando
  void pausar();                               // desliga MQTT e Wi-Fi (captura); bloqueia ate terminar (ate 10 s)
  void retomar();
  int64_t relogio_unix();                      // -1 se o relogio ainda nao foi sincronizado
  void imprimir(Print& p);
  uint32_t ultimo_seq_comando();
  uint32_t pilha_minima();                     // bytes livres no pior momento da pilha da tarefa
  bool chave(uint8_t out[32]);                 // chave HMAC carregada
}

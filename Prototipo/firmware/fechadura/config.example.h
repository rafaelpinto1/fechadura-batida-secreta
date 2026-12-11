// config.example.h -- copie para config.h (que NAO vai para o git) e preencha.
// Tudo o que e segredo ou depende da instalacao fica aqui. Itens marcados AJUSTAVEL nao vem do contrato
// (PROTOCOLO.md) nem do codigo de referencia: sao escolhas de engenharia sem valor medido; calibrar nos testes T1 a T10.
// O servidor/preparar.py gera um trecho pronto (servidor/saida/config_<id>.h) com os macros MQTT_*, CHAVE_HMAC_HEX,
// CERT_CA_PEM e ID_PORTA; se os nomes dele divergirem destes, ajuste um dos dois lados.
#pragma once

// ---------------- identidade e segredos (contrato, Secoes 2 e 4) ----------------
#define ID_PORTA          "porta1"                    // [a-z0-9_-]{1,24}; tambem e o usuario e o client id MQTT
#define MQTT_SERVIDOR     "COLOQUE_O_IP_OU_NOME"      // deve constar nos nomes alternativos do certificado do servidor
#define MQTT_PORTA        8883
#define MQTT_USUARIO      ID_PORTA
#define MQTT_SENHA        "COLOQUE_A_SENHA_MQTT"
#define CHAVE_HMAC_HEX    "0000000000000000000000000000000000000000000000000000000000000000"  // 64 hex; zeros = nao configurado
#define CERT_CA_PEM \
  "-----BEGIN CERTIFICATE-----\n" \
  "COLE_AQUI_O_CERTIFICADO_DA_CA_(servidor/certs/ca.crt)\n" \
  "-----END CERTIFICATE-----\n"

// ---------------- rede ----------------
#define REDE_USAR_ETHERNET 0                          // 0 = Wi-Fi (C6 via ESP-Hosted), 1 = Ethernet (cabo)
#define WIFI_SSID         "COLOQUE_O_SSID"
#define WIFI_SENHA        "COLOQUE_A_SENHA_WIFI"
// Pinos SDIO do ESP-Hosted: o pacote 3.3.13 ja usa CLK18 CMD19 D0 14 D1 15 D2 16 D3 17 RST54 (padrao das placas P4).
// So defina se descobrir que esta placa usa outros (NAO VERIFICADO nesta placa):
// #define HOSTED_PINOS_PERSONALIZADOS 18, 19, 14, 15, 16, 17, 54   // clk, cmd, d0, d1, d2, d3, rst
// Ethernet (so se REDE_USAR_ETHERNET = 1). Valores da variante "ESP32-P4 Function EV" do pacote e do esquema publicado
// da JC-ESP32P4-M3-DEV (PHY IP101, endereco 1): NAO VERIFICADOS em hardware.
#define ETH_PHY_TIPO      ETH_PHY_IP101
#define ETH_PHY_ENDERECO  1
#define ETH_PINO_MDC      31
#define ETH_PINO_MDIO     52
#define ETH_PINO_POWER    51
#define NTP_SERVIDOR_1    "pool.ntp.org"
#define NTP_SERVIDOR_2    "time.google.com"

// ---------------- sensor e amostragem (contrato, Secao 6.7) ----------------
#define PINO_SENSOR       20                          // ADC1, unico pino analogico livre
#define AMOSTRAGEM_CONTINUA 0                         // 0 = analogRead por temporizador (padrao); 1 = analogContinuous (nao testado)
#define AMOSTRAS_POR_TICK 1                           // AJUSTAVEL: leituras analogRead medias por tick (1 = sem media); com 7,1 kHz cabem ate ~6 a 1 kHz

// ---------------- deteccao (contrato, Secao 6.1) ----------------
#define FAIXA_FILTRO_LO_HZ 225.0f                     // padrao do contrato; a faixa definitiva sai do teste T1
#define FAIXA_FILTRO_HI_HZ 375.0f
#define PISO_PROVISORIO   30.0f                       // AJUSTAVEL: piso theta (unidades do conversor) antes do 1o cadastro; calibrar em T1
#define SERVO_SILENCIO_MS 500                         // AJUSTAVEL: ignora batidas por este tempo apos o fim de um movimento da trava

// ---------------- decisao (contrato, Secao 6.2) ----------------
#define DELTA_TOLERANCIA  0.12f                       // contrato: 0,12 por padrao; calibrada no prototipo

// ---------------- servo (contrato: GPIO 4, 50 Hz; angulos e larguras AJUSTAVEIS) ----------------
#define PINO_SERVO        4
#define SERVO_US_MIN      500                         // AJUSTAVEL: largura do pulso a 0 grau (tipico de micro servo; confira o datasheet)
#define SERVO_US_MAX      2500                        // AJUSTAVEL: largura do pulso a 180 graus
#define SERVO_ANGULO_TRANCADA 180                       // AJUSTAVEL
#define SERVO_ANGULO_ABERTA   83                      // AJUSTAVEL
#define SERVO_ANGULO_CONFIRMA -25                      // AJUSTAVEL: deslocamento curto de confirmacao (a partir da posicao trancada)
#define SERVO_CONFIRMA_MS 250                         // AJUSTAVEL: duracao de cada movimento curto
#define SERVO_FALHA_PULSOS 2                          // AJUSTAVEL: pulsos quando o cadastro falha (o contrato nao define)

// ---------------- depuracao ----------------
#define MEDIR_TEMPOS      1                           // contadores de ciclos por etapa (custo de poucos ciclos por amostra)

// ---------------- prototipo de bancada (07 a 10/12/2026) ----------------
// Sem disco piezo: o microfone do computador capta as batidas, o computador acha os inicios (mesma regra) e os envia pela
// serial (comando b). A placa decide, move a trava, apita e publica o evento por MQTT/TLS.
#define SENSOR_EXTERNO     1
#define PINO_BUZZER        20                         // buzzer ATIVO (aviso sonoro); o mesmo GPIO do sensor, que nao existe aqui
#define SERVO_PULSO_MANUAL 0                          // 1 se o servo nao andar com ledc

# Firmware da fechadura (ESP32-P4, Guition JC-ESP32P4-M3-DEV)

Contrato: `../../PROTOCOLO.md`. Compilar: `arduino-cli compile --fqbn esp32:esp32:esp32p4 firmware/fechadura` (core 3.3.13).
Antes: copiar `config.example.h` para `config.h` (fora do git) e preencher. Sem config valida a rede fica desligada e a decisao local funciona.

## Modulos
| Arquivo | Responsabilidade |
|---|---|
| `amostragem` | ADC GPIO 20 a taxa estavel (temporizador + `analogRead`; opcional `analogContinuous`) |
| `filtro` | Butterworth passa-faixa ordem 4, 4 biquads, projetado no firmware (faixa em `config.h`) |
| `deteccao` | envoltoria, janelas 8/100 ms com folga de 5, regra de inicio, custo constante por amostra |
| `decisao` | intervalos normalizados, distancia, margem, padrao do cadastro, mediana |
| `nucleo` | tentativa, decisao, bloqueio, cadastro, comandos, telemetria; roda so na tarefa de amostragem |
| `trava` | servo (ledc, 50 Hz), sem bloqueio |
| `armazenamento` | NVS: padrao, theta, ultimo s de comando, bloco de sequencia |
| `assinatura` | HMAC-SHA256 (mbedtls), tempo constante, verificacao de comando |
| `eventos` | fila de 64, sequencia em blocos de 64, corpo JSON assinado |
| `rede` | tarefa no nucleo 0: Wi-Fi/Ethernet, NTP, MQTT TLS (esp-mqtt), reconexao 1 a 60 s |
| `captura` | captura bruta (Secao 7) |
| `console`, `metricas`, `autoteste` | serial, contadores por etapa, comando `t` |

## Escolhas
- **Amostragem**: `analogRead` (~140 us) disparado por temporizador de hardware a 1000 Hz; a interrupcao so acorda a tarefa (prioridade `MAX-2`, nucleo 1). Ticks que a tarefa nao atende contam como `perdidas`. O jitter e medido (latencia interrupcao->tarefa e erro do intervalo entre leituras) e impresso por `d`/`m`. `analogContinuous` (`AMOSTRAGEM_CONTINUA 1`) le a 16*fs com media de 16 conversoes por amostra; nao testado, cai no padrao se falhar.
- **MQTT**: `esp-mqtt` do core, nao o PubSubClient: este so publica em QoS 0 e o contrato pede QoS 1 (evento, estado, comando e Last Will). Eventos saem da fila quando `esp_mqtt_client_publish` aceita; a retransmissao de QoS 1 fica com a biblioteca (um duplicado e rejeitado pela aplicacao como `repeticao`).
- **Parametros novos (ajustaveis, sem medida)**: `PISO_PROVISORIO`, `SERVO_*` (angulos, pulsos, silencio), `SERVO_FALHA_PULSOS`, `AMOSTRAS_POR_TICK`. Janela do pico (300 ms) vem de `realcont.label()`.
- **Sem padrao cadastrado**, as tentativas sao ignoradas (nao geram evento nem contam para o bloqueio); o contrato nao diz.
- **Extensoes ao console** (alem da Secao 6.6): `t` autoteste, `m` relatorio, `M` zera contadores, `r` rede.
- Leitor de JSON do comando: so objeto plano, textos sem `\`, inteiros em digitos (o verificador Python aceita `1.0`).

## Autoteste
`referencia/gerar_vetores.py` gera `autoteste_vetores.h` a partir de `referencia/modelo_ref.py` (espelho em float32/float64 do nucleo) e de `ferramentas/protocolo.py`. `py referencia/test_referencia.py` roda 19 testes sem hardware. Na placa, `t` repete: resposta do filtro vs scipy, inicios de batida e picos de 10 casos sinteticos, padrao do cadastro, decisao, HMAC, 14 casos de verificacao de comando e 7 corpos de evento. Tolerancias: inicio +-2 amostras, margem +-0,01 (o compilador pode usar FMA).

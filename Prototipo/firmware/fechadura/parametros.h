// parametros.h -- constantes do contrato (PROTOCOLO.md) e derivadas. Nada aqui e segredo.
#pragma once
#include <stdint.h>
#include "config.h"

// Opcoes do prototipo de bancada (definidas em config.h; estes sao os padroes quando faltam la)
#ifndef SENSOR_EXTERNO
#define SENSOR_EXTERNO 0          // 1 = os inicios das batidas chegam pela serial (comando b); o ADC e o detector ficam desligados
#endif
#ifndef PINO_BUZZER
#define PINO_BUZZER -1            // GPIO de um buzzer ATIVO usado como aviso sonoro (-1 = nao ha)
#endif
#ifndef SERVO_PULSO_MANUAL
#define SERVO_PULSO_MANUAL 0      // 1 = pulso do servo gerado no laco principal (como no atuador_pc), em vez de ledc
#endif

// Secao 6.1 (Algoritmo 1 do texto, onsets_rule de Codigo/realcont.py)
constexpr uint32_t FS_HZ          = 1000;       // taxa de amostragem do detector
constexpr int  MEDIA_MOVEL_MS     = 4;          // media movel da envoltoria
constexpr int  JANELA_RAPIDA_MS   = 8;          // a_t
constexpr int  FOLGA_MS           = 5;
constexpr int  JANELA_LENTA_MS    = 100;        // b_t
constexpr double RAZAO_RHO        = 3.0;
constexpr double EPS_RAZAO        = 1e-9;       // o mesmo "1e-9" de onsets_rule: a > rho*(b+1e-9)
constexpr int  REFRATARIO_MS      = 100;
constexpr int  FIM_TENTATIVA_MS   = 1500;
constexpr int  BATIDAS_MAX        = 16;
constexpr int  K_MIN              = 4;
constexpr int  K_MAX              = 16;
constexpr double PISO_FRACAO      = 0.10;       // theta = 10% do pico tipico
constexpr int  PICO_JANELA_MS     = 300;        // janela do pico de cada batida: e[i:i+300] de realcont.label()

// Secao 6.2 e 6.3
constexpr uint32_t TEMPO_ABERTA_MS      = 5000;
constexpr int      REJEICOES_BLOQUEIO   = 5;
constexpr uint32_t TEMPO_BLOQUEIO_MS    = 300000;
constexpr int      EXECUCOES_CADASTRO   = 3;
constexpr uint32_t EXPIRA_CADASTRO_MS   = 60000;

// Secoes 4, 5 e 6.4/6.5
constexpr int      TAMANHO_MAX_MSG      = 512;
constexpr uint32_t BLOCO_SEQ            = 64;
constexpr int      FILA_EVENTOS         = 64;
constexpr uint32_t FILA_Q_ESPERA_US     = 5000000;   // campo q
constexpr uint32_t JANELA_RELOGIO_S     = 30;
constexpr uint32_t INTERVALO_TELEM_MS   = 60000;
constexpr uint32_t INTERVALO_CMD_INVALIDO_MS = 10000;
constexpr uint32_t KEEPALIVE_S          = 30;
constexpr uint32_t RECONEXAO_MIN_S      = 1;
constexpr uint32_t RECONEXAO_MAX_S      = 60;
constexpr uint32_t SERIAL_BAUD          = 460800;

// Derivadas (amostras)
constexpr int N_MA   = MEDIA_MOVEL_MS   * FS_HZ / 1000;     // 4
constexpr int N_JR   = JANELA_RAPIDA_MS * FS_HZ / 1000;     // 8
constexpr int N_FOLGA= FOLGA_MS         * FS_HZ / 1000;     // 5
constexpr int N_JL   = JANELA_LENTA_MS  * FS_HZ / 1000;     // 100
constexpr int N_BUF  = N_JR + N_FOLGA + N_JL;               // 113 valores, como no contrato
constexpr int N_REFRATARIO = REFRATARIO_MS * FS_HZ / 1000;
constexpr int N_FIM_TENT   = FIM_TENTATIVA_MS * FS_HZ / 1000;
constexpr int N_PICO_JAN   = PICO_JANELA_MS * FS_HZ / 1000;

enum Origem : uint8_t { ORIG_BATIDA = 0, ORIG_PAINEL = 1, ORIG_SERIAL = 2 };
enum Resultado : uint8_t { RES_ACEITO = 0, RES_REJEITADO = 1, RES_BLOQUEADO = 2, RES_CADASTRO = 3 };
enum EstadoPorta : uint8_t { EST_TRANCADA = 0, EST_ABERTA = 1, EST_BLOQUEADA = 2 };

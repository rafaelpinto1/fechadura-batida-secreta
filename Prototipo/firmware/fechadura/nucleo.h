// nucleo.h -- logica da fechadura, toda executada na tarefa de amostragem (uma unica tarefa: sem corridas internas).
//   deteccao -> tentativa -> decisao -> trava + estado + evento; cadastro; bloqueio; comandos.
// Outras tarefas (rede, console) so usam: comando() (fila), estado(), telemetria_pedir/ler e os contadores.
#pragma once
#include <Arduino.h>
#include "parametros.h"
#include "decisao.h"
#include "deteccao.h"

namespace Nucleo {
  enum CmdTipo : uint8_t { CMD_ABRIR = 0, CMD_CADASTRAR = 1, CMD_APAGAR = 2, CMD_TENTATIVA = 3 };

  void iniciar();                                   // carrega NVS, projeta o filtro, trava na posicao trancada
  void amostra(uint16_t raw, int64_t t_us);         // callback da amostragem (tarefa de amostragem)
  void retomar();                                   // depois da captura: zera detector e tentativa e reinstala a callback
  bool comando(CmdTipo t, Origem o);                // enfileira (qualquer tarefa); false se a fila estiver cheia

  // Sensor externo (SENSOR_EXTERNO): n inicios de batida em ms, crescentes, medidos fora da placa. A decisao, a trava, o
  // bloqueio, o cadastro e o evento seguem o mesmo caminho das batidas detectadas na placa.
  bool tentativa_externa(const uint32_t* inicios_ms, uint8_t n);

  EstadoPorta estado();
  const char* nome_estado(EstadoPorta e);
  bool cadastro_ativo();
  uint8_t cadastro_execucoes();                     // execucoes ja aceitas (0 a 3)
  const Padrao& padrao();
  double delta();

  // Telemetria: a tarefa de amostragem entrega um instantaneo dos ultimos periodos e zera os acumuladores.
  void telemetria_pedir();
  bool telemetria_ler(uint32_t* pico, float* fundo);   // false enquanto o instantaneo nao ficou pronto

  struct Contadores { uint32_t onsets, tentativas, aceitas, rejeitadas, bloqueadas, sem_padrao, cadastros, comandos; };
  Contadores contadores();
  void imprimir_estado(Print& p);
  bool projetar_filtro(SecaoBiquad* s);              // faixa de config.h
}

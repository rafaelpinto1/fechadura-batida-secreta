// eventos.h -- fila de eventos (64 posicoes, em RAM) e montagem do corpo assinado (Secoes 4.1 e 6.4).
// - O numero de sequencia s e atribuido na criacao do evento, a partir de um contador reservado em blocos de 64 na NVS:
//   ao ligar soma-se 64 ao valor gravado e grava-se; depois grava-se de novo a cada 64 eventos. Assim s nunca se repete
//   apos reiniciar e a flash e pouco escrita (igual a ContadorEmBlocos de ferramentas/protocolo.py).
// - Fila cheia: descarta o mais antigo (e conta). A fila pode ser alimentada por mais de uma tarefa (mutex).
// - Os horarios e e t sao calculados na hora de PUBLICAR (relogio sincronizado): t = agora - tempo decorrido desde o evento.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "parametros.h"

struct EventoPend {
  int64_t t_us;          // esp_timer_get_time() na criacao
  uint32_t seq;
  uint8_t origem, resultado, n;
  bool tem_m;
  float m;
};

namespace Eventos {
  void iniciar();                                   // carrega e reserva o bloco de sequencia
  uint32_t criar(Origem o, Resultado r, uint8_t n, bool tem_m, float m);   // devolve s (0 se o contador esgotou)
  bool espiar(EventoPend* e);                       // copia o mais antigo sem remover
  void remover_primeiro();
  uint32_t tamanho();
  uint32_t descartados();
  uint32_t ultimo_seq();
  bool avancar_seq(uint32_t minimo);            // so aumenta: usado quando a porta troca de publicador e o servidor ja aceitou s maior
  // Corpo JSON compacto, na ordem do contrato. Devolve o tamanho (sem NUL) ou 0 se nao couber.
  size_t formatar_corpo(const EventoPend& ev, const char* id_porta, int64_t agora_unix, int64_t agora_us, char* buf, size_t cap);
  // Corpo assinado completo: corpo|mac. Devolve o tamanho.
  size_t montar_mensagem(const EventoPend& ev, const uint8_t* chave, size_t n_chave, const char* id_porta, int64_t agora_unix,
                         int64_t agora_us, char* buf, size_t cap);
}

// armazenamento.h -- memoria nao volatil (Preferences/NVS). Secao 6.4 do contrato.
// Guarda: padrao (k, intervalos) e piso theta; ultimo s de comando aceito; limite do bloco de sequencia dos eventos.
// O padrao NUNCA sai do dispositivo. Obs.: escrever na flash suspende o cache de instrucoes por alguns ms, o que pode atrasar
// a amostragem (ver LEIAME.md); por isso as gravacoes sao raras (cadastro, comando aceito, a cada 64 eventos).
#pragma once
#include <stdint.h>
#include "decisao.h"

namespace Armazenamento {
  bool iniciar();
  bool carregar_padrao(Padrao* p);
  bool salvar_padrao(const Padrao& p);
  void apagar_padrao();
  uint32_t ler_seq_reservado();                 // limite do bloco de sequencia de eventos (0 se nunca gravado)
  bool gravar_seq_reservado(uint32_t v);
  uint32_t ler_seq_comando();                   // ultimo s de comando aceito
  bool gravar_seq_comando(uint32_t v);
}

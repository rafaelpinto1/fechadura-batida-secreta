// console.h -- console serial (460800 baud), uma letra por comando (PROTOCOLO.md Secao 6.6) mais extensoes marcadas.
//   s estado e parametros   g cadastrar   a abrir   d liga/desliga depuracao (e imprime o relatorio de tempos)
//   c captura (Secao 7)     z apagar o padrao   ? ajuda
//   extensoes: t autoteste, m relatorio de tempos/memoria/jitter, M zera os contadores, r estado da rede
#pragma once
#include <Arduino.h>

namespace Console {
  void iniciar();
  void atender();                   // chamar no laco principal: le comandos e esvazia as mensagens de depuracao
  void relatorio(Print& p);
}

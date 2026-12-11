// autoteste.h -- comando serial `t`: repete na placa os vetores de referencia/gerar_vetores.py (sinal sintetico -> inicios de
// batida -> intervalos -> decisao; filtro; HMAC; verificacao de comando; corpo de evento) e compara com tolerancia.
// Usa objetos proprios: nao mexe no detector, no padrao nem na fila de eventos da fechadura. Roda no laco principal, enquanto
// a amostragem continua em outra tarefa.
#pragma once
#include <Arduino.h>

namespace Autoteste {
  bool executar(Print& p);     // true se tudo passou
}

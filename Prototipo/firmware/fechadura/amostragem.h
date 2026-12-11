// amostragem.h -- leitura do ADC (GPIO 20, 12 bits, atenuacao 11 dB) a taxa estavel.
//
// ESCOLHA (documentada):
//  * Padrao (AMOSTRAGEM_CONTINUA 0): temporizador de hardware (gptimer) a fs Hz; a interrupcao (em IRAM) so incrementa um
//    contador, grava o instante e acorda a tarefa de amostragem (prioridade alta, nucleo 1) que faz UMA analogRead
//    (~140 us, 7,1 kHz medido nesta placa) e entrega a amostra ao consumidor. Ticks que passam sem a tarefa conseguir
//    ler (a tarefa so volta depois de um tick novo) sao contados como "perdidas"; a amostra nao e recuperada depois.
//    Jitter medido em cada amostra: (a) latencia = instante em que a tarefa acordou - instante da interrupcao; (b) erro do
//    intervalo entre leituras consecutivas = (t_leitura[k] - t_leitura[k-1]) - periodo. Ambos sao impressos pelo comando
//    de depuracao. A interrupcao em si e disparada pelo contador de hardware, sem deriva.
//  * Opcional (AMOSTRAGEM_CONTINUA 1): API analogContinuous do core: o ADC converte sozinho por DMA a 16*fs com 16
//    conversoes por pino por "quadro"; cada leitura devolve a media de 16 conversoes = 1 amostra a fs Hz, cronometrada
//    pelo hardware (sem jitter de tarefa, e com sobreamostragem 16x). Na P4 o limite inferior do conversor e 611 Hz e o
//    superior 83333 Hz; 16*fs precisa caber. NAO foi testado em hardware; se analogContinuous() falhar, cai no padrao.
//    Custo: o core aloca e libera um buffer DMA a cada leitura (analogContinuousRead).
// A callback roda NA tarefa de amostragem: nao pode bloquear.
#pragma once
#include <stdint.h>

typedef void (*AmostraCb)(uint16_t raw, int64_t t_us);

struct AmostragemStats {
  uint32_t fs_pedida, fs_efetiva_milihz;       // fs_efetiva = 1e9 / periodo medio das leituras (mHz)
  uint32_t amostras, perdidas;
  int32_t lat_min_us, lat_max_us; uint32_t lat_soma_us;               // latencia interrupcao -> tarefa
  int32_t erro_min_us, erro_max_us; int64_t erro_soma_us;             // erro do intervalo entre leituras
  uint32_t leituras_erro;                                             // leituras do ADC que falharam
  bool continuo;
};

namespace Amostragem {
  bool iniciar(uint32_t fs_hz, AmostraCb cb);   // cria tarefa e temporizador; troca fs/cb se ja estiver rodando
  void parar();                                  // para o temporizador; a tarefa fica ociosa
  void definir_cb(AmostraCb cb);
  AmostragemStats stats();
  void zerar_stats();
  bool continuo_ativo();
  uint32_t pilha_minima();                       // bytes livres no pior momento da pilha da tarefa
}

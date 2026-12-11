// assinatura.h -- Secao 4 do contrato: <corpo>|<mac>, HMAC-SHA256 em hexadecimal minusculo, verificacao de comando.
// A verificacao segue ferramentas/protocolo.py (verificar_comando) na mesma ordem de regras:
//   1 formato (tem '|', ate 512 bytes, mac com 64 hexadecimais)   2 mac (tempo constante)   3 json (campos e tipos, d = id)
//   4 janela (relogio sincronizado e |agora - e| <= 30 s)         5 repeticao (s > ultimo s aceito)
// O mac e calculado sobre os bytes do corpo exatamente como chegaram; so depois do mac valido o corpo e interpretado.
// Divergencias deliberadas do verificador de referencia (que e JSON completo): este leitor e minimo e so aceita objeto plano,
// textos sem escape ('\') e inteiros escritos como digitos (sem "1.0" nem "1e0"); o resto vai para o motivo "json".
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace Assinatura {
  enum Motivo : uint8_t { OK = 0, FORMATO, MAC, JSON, JANELA, REPETICAO };
  const char* nome(Motivo m);

  bool hex_para_bytes(const char* hex, size_t n_bytes, uint8_t* out);     // exige 2*n_bytes hexadecimais
  void hmac_sha256(const uint8_t* chave, size_t n_chave, const uint8_t* dados, size_t n, uint8_t saida[32]);
  void mac_hex(const uint8_t* chave, size_t n_chave, const uint8_t* dados, size_t n, char saida[65]);
  bool igual_constante(const uint8_t* a, const uint8_t* b, size_t n);     // tempo independente do conteudo
  // corpo|mac em saida. Devolve o tamanho total, ou 0 se passar de 512 bytes ou nao couber em cap.
  size_t assinar(const uint8_t* chave, size_t n_chave, const char* corpo, size_t n, char* saida, size_t cap);

  enum TipoComando : uint8_t { CMD_ABRIR = 0, CMD_CADASTRAR = 1 };
  struct Comando { uint32_t s; int64_t e; TipoComando c; char u[25]; };
  // agora_unix < 0 = relogio nao sincronizado (motivo JANELA).
  Motivo verificar_comando(const uint8_t* msg, size_t n, const uint8_t* chave, size_t n_chave, const char* id_porta,
                           int64_t agora_unix, uint32_t ultimo_seq, Comando* out);
}

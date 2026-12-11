#include "assinatura.h"
#include <string.h>
#include <stdlib.h>
#include "mbedtls/md.h"
#include "parametros.h"
#include "metricas.h"

namespace Assinatura {

const char* nome(Motivo m) {
  static const char* N[] = {"ok", "formato", "mac", "json", "janela", "repeticao"};
  return N[m];
}

static int hexval(int c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

bool hex_para_bytes(const char* hex, size_t n_bytes, uint8_t* out) {
  if (strlen(hex) != 2 * n_bytes) return false;
  for (size_t i = 0; i < n_bytes; i++) {
    const int h = hexval(hex[2 * i]), l = hexval(hex[2 * i + 1]);
    if (h < 0 || l < 0) return false;
    out[i] = (uint8_t)(h * 16 + l);
  }
  return true;
}

void hmac_sha256(const uint8_t* chave, size_t n_chave, const uint8_t* dados, size_t n, uint8_t saida[32]) {
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), chave, n_chave, dados, n, saida);
}

void mac_hex(const uint8_t* chave, size_t n_chave, const uint8_t* dados, size_t n, char saida[65]) {
  uint8_t h[32];
  hmac_sha256(chave, n_chave, dados, n, h);
  static const char* D = "0123456789abcdef";
  for (int i = 0; i < 32; i++) { saida[2 * i] = D[h[i] >> 4]; saida[2 * i + 1] = D[h[i] & 15]; }
  saida[64] = 0;
}

bool igual_constante(const uint8_t* a, const uint8_t* b, size_t n) {
  uint8_t d = 0;
  for (size_t i = 0; i < n; i++) d |= (uint8_t)(a[i] ^ b[i]);
  return d == 0;
}

size_t assinar(const uint8_t* chave, size_t n_chave, const char* corpo, size_t n, char* saida, size_t cap) {
  const size_t total = n + 1 + 64;
  if (total > (size_t)TAMANHO_MAX_MSG || total + 1 > cap) return 0;
  MET_INICIO();
  memcpy(saida, corpo, n);
  saida[n] = '|';
  mac_hex(chave, n_chave, (const uint8_t*)corpo, n, saida + n + 1);   // escreve 64 + NUL
  MET_FIM(M_ASSINAR);
  return total;
}

// ---- leitor minimo de objeto JSON plano --------------------------------------------------------------------------------
struct Par { char chave[8]; bool eh_texto; char txt[32]; int64_t num; bool tem_num_valido; };

static const char* pula(const char* p, const char* f) { while (p < f && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++; return p; }

// Devolve false se o corpo nao for um objeto plano aceitavel.
static bool ler_objeto(const char* p, const char* f, Par* pares, int* np, int max) {
  p = pula(p, f);
  if (p >= f || *p != '{') return false;
  p = pula(p + 1, f);
  *np = 0;
  if (p < f && *p == '}') return pula(p + 1, f) == f;
  for (;;) {
    if (*np >= max) return false;
    Par& r = pares[(*np)++];
    r.eh_texto = false; r.tem_num_valido = false; r.txt[0] = 0; r.num = 0;
    if (p >= f || *p != '"') return false;
    p++;
    size_t i = 0;
    while (p < f && *p != '"') { if (*p == '\\' || (uint8_t)*p < 0x20 || i + 1 >= sizeof(r.chave)) return false; r.chave[i++] = *p++; }
    if (p >= f) return false;
    r.chave[i] = 0; p++;
    p = pula(p, f);
    if (p >= f || *p != ':') return false;
    p = pula(p + 1, f);
    if (p >= f) return false;
    if (*p == '"') {
      p++; i = 0; r.eh_texto = true;
      while (p < f && *p != '"') { if (*p == '\\' || (uint8_t)*p < 0x20 || i + 1 >= sizeof(r.txt)) return false; r.txt[i++] = *p++; }
      if (p >= f) return false;
      r.txt[i] = 0; p++;
    } else {
      const char* q = p;
      bool neg = false;
      if (q < f && *q == '-') { neg = true; q++; }
      if (q >= f || *q < '0' || *q > '9') return false;
      int64_t v = 0; int dig = 0;
      while (q < f && *q >= '0' && *q <= '9') { v = v * 10 + (*q - '0'); q++; if (++dig > 15) return false; }
      r.num = neg ? -v : v; r.tem_num_valido = true;
      p = q;
    }
    p = pula(p, f);
    if (p < f && *p == ',') { p = pula(p + 1, f); continue; }
    if (p < f && *p == '}') return pula(p + 1, f) == f;
    return false;
  }
}

static const Par* acha(const Par* pares, int n, const char* k) {
  for (int i = 0; i < n; i++) if (strcmp(pares[i].chave, k) == 0) return &pares[i];
  return nullptr;
}

Motivo verificar_comando(const uint8_t* msg, size_t n, const uint8_t* chave, size_t n_chave, const char* id_porta,
                         int64_t agora, uint32_t ultimo_seq, Comando* out) {
  // 1. formato
  if (n > (size_t)TAMANHO_MAX_MSG) return FORMATO;
  int sep = -1;
  for (int i = (int)n - 1; i >= 0; i--) if (msg[i] == '|') { sep = i; break; }     // ultimo '|'
  if (sep < 0) return FORMATO;
  const size_t n_corpo = (size_t)sep;
  const uint8_t* mac = msg + sep + 1;
  if (n - n_corpo - 1 != 64) return FORMATO;
  for (int i = 0; i < 64; i++) if (hexval(mac[i]) < 0) return FORMATO;
  // 2. mac, em tempo constante, contra o hexadecimal MINUSCULO calculado
  char esperado[65];
  mac_hex(chave, n_chave, msg, n_corpo, esperado);
  if (!igual_constante((const uint8_t*)esperado, mac, 64)) return MAC;
  // 3. json
  Par pares[8]; int np = 0;
  if (!ler_objeto((const char*)msg, (const char*)msg + n_corpo, pares, &np, 8)) return JSON;
  if (np != 6) return JSON;                                                     // v d s e c u, nem mais nem menos
  const Par *pv = acha(pares, np, "v"), *pd = acha(pares, np, "d"), *ps = acha(pares, np, "s"), *pe = acha(pares, np, "e"),
            *pc = acha(pares, np, "c"), *pu = acha(pares, np, "u");
  if (!pv || !pd || !ps || !pe || !pc || !pu) return JSON;
  if (pv->eh_texto || !pv->tem_num_valido || pv->num != 1) return JSON;
  if (!pd->eh_texto || strcmp(pd->txt, id_porta) != 0) return JSON;
  if (ps->eh_texto || !ps->tem_num_valido) return JSON;
  if (pe->eh_texto || !pe->tem_num_valido) return JSON;
  if (!pc->eh_texto) return JSON;
  TipoComando tipo;
  if (strcmp(pc->txt, "abrir") == 0) tipo = CMD_ABRIR;
  else if (strcmp(pc->txt, "cadastrar") == 0) tipo = CMD_CADASTRAR;
  else return JSON;
  if (!pu->eh_texto) return JSON;
  // 4. janela
  if (agora < 0) return JANELA;
  const int64_t dif = agora - pe->num;
  if ((dif < 0 ? -dif : dif) > (int64_t)JANELA_RELOGIO_S) return JANELA;
  // 5. repeticao
  if (ps->num > 4294967295LL) return JSON;
  if (ps->num < 1 || (uint64_t)ps->num <= ultimo_seq) return REPETICAO;
  if (out) {
    out->s = (uint32_t)ps->num; out->e = pe->num; out->c = tipo;
    strncpy(out->u, pu->txt, sizeof(out->u) - 1); out->u[sizeof(out->u) - 1] = 0;
  }
  return OK;
}

}  // namespace Assinatura

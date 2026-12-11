#include "armazenamento.h"
#include <Preferences.h>
#include <string.h>
#include "metricas.h"

namespace Armazenamento {
static Preferences pref;
static bool ok = false;
struct Blob { uint32_t magia; uint8_t k; uint8_t pad[3]; float theta; float p[K_MAX - 1]; };
static const uint32_t MAGIA = 0x46454331u;      // "FEC1": versao 1 do formato

bool iniciar() { ok = pref.begin("fechadura", false); return ok; }

bool carregar_padrao(Padrao* p) {
  if (!ok) return false;
  Blob b;
  if (pref.getBytesLength("padrao") != sizeof(b)) return false;
  pref.getBytes("padrao", &b, sizeof(b));
  if (b.magia != MAGIA || b.k < K_MIN || b.k > K_MAX) return false;
  p->k = b.k; p->theta = b.theta;
  memcpy(p->p, b.p, sizeof(b.p));
  p->valido = true;
  return true;
}

bool salvar_padrao(const Padrao& p) {
  if (!ok) return false;
  MET_INICIO();
  Blob b; memset(&b, 0, sizeof(b));
  b.magia = MAGIA; b.k = p.k; b.theta = p.theta;
  memcpy(b.p, p.p, sizeof(b.p));
  const bool r = pref.putBytes("padrao", &b, sizeof(b)) == sizeof(b);
  MET_FIM(M_NVS);
  return r;
}

void apagar_padrao() { if (ok) pref.remove("padrao"); }

uint32_t ler_seq_reservado() { return ok ? pref.getUInt("seqres", 0) : 0; }
bool gravar_seq_reservado(uint32_t v) {
  if (!ok) return false;
  MET_INICIO();
  const bool r = pref.putUInt("seqres", v) == sizeof(uint32_t);
  MET_FIM(M_NVS);
  return r;
}
uint32_t ler_seq_comando() { return ok ? pref.getUInt("seqcmd", 0) : 0; }
bool gravar_seq_comando(uint32_t v) {
  if (!ok) return false;
  MET_INICIO();
  const bool r = pref.putUInt("seqcmd", v) == sizeof(uint32_t);
  MET_FIM(M_NVS);
  return r;
}
}  // namespace Armazenamento

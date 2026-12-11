// autoteste_vetores.h -- GERADO por referencia/gerar_vetores.py. NAO EDITE (rode o script de novo).
// Valores esperados do modelo de referencia (modelo_ref.py) e de ferramentas/protocolo.py.
#pragma once
#include <stdint.h>

#define AT_FS 1000
#define AT_SEED 0x2545F491u
#define AT_RUIDO 3
#define AT_AMP0 400
#define AT_DECAI_NUM 244      /* amp <- (amp*244)>>8 a cada amostra */
#define AT_COMP 200
#define AT_PISO_PROV 20.0f
#define AT_DELTA 0.12
#define AT_TOL_ONSET 2
#define AT_TOL_MARGEM 0.010
#define AT_TOL_PADRAO 0.005

#define AT_N_FREQ 10
static const float AT_FREQ_HZ[AT_N_FREQ] = {50.0f, 100.0f, 200.0f, 225.0f, 250.0f, 300.0f, 340.0f, 375.0f, 420.0f, 500.0f};
static const double AT_MAG_SCIPY[AT_N_FREQ] = {0.000216601923, 0.00450765506, 0.285646055, 0.707106781, 0.977728242, 0.999999999, 0.999306638, 0.707106781, 0.0461395958, 0};
#define AT_TOL_MAG 0.0001

struct AtCaso { const char* nome; uint8_t n_ini; uint16_t ini_ms[16]; uint16_t dur_ms; };
struct AtEsperado { uint8_t n; int32_t onset[16]; float pico[16]; };
#define AT_N_CAD 3
#define AT_N_TESTES 7
static const AtCaso AT_CASOS[10] = {
  {"cad1", 6, {600, 900, 1100, 1500, 1700, 2100}, 3800},
  {"cad2", 6, {600, 904, 1097, 1505, 1696, 2103}, 3803},
  {"cad3", 6, {600, 895, 1104, 1497, 1705, 2096}, 3796},
  {"igual_com_jitter", 6, {700, 1006, 1193, 1604, 1795, 2208}, 3908},
  {"mais_lento_x1_25", 6, {600, 975, 1225, 1725, 1975, 2475}, 4175},
  {"mais_rapido_x0_8", 6, {600, 840, 1000, 1320, 1480, 1800}, 3500},
  {"ritmo_diferente", 6, {600, 800, 1300, 1450, 2150, 2350}, 4050},
  {"cinco_batidas", 5, {600, 900, 1100, 1500, 1700}, 3400},
  {"sete_batidas", 7, {600, 900, 1100, 1500, 1700, 2100, 2500}, 4200},
  {"so_ruido", 0, {0}, 4200},
};
static const AtEsperado AT_ESP[10] = {
  {6, {599, 899, 1099, 1499, 1699, 2099, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 195.8389f, 195.3127f, 194.6972f, 194.9863f, 195.2783f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {599, 903, 1096, 1504, 1695, 2102, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 194.0439f, 194.7187f, 195.5742f, 193.9472f, 194.0117f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {599, 894, 1103, 1496, 1704, 2095, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 194.5065f, 195.6274f, 195.4863f, 194.7449f, 194.3837f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {699, 1005, 1192, 1603, 1794, 2207, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.5059f, 195.2160f, 194.6479f, 193.4577f, 193.8614f, 194.9289f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {599, 974, 1224, 1724, 1974, 2474, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 195.1458f, 194.6751f, 194.8902f, 194.7237f, 195.4904f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {599, 839, 999, 1319, 1479, 1799, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 194.5986f, 194.8471f, 195.0534f, 196.8512f, 195.5824f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {6, {599, 799, 1299, 1449, 2149, 2349, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 193.8272f, 196.2083f, 195.6305f, 193.7913f, 195.7786f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {5, {599, 899, 1099, 1499, 1699, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 195.8389f, 195.3127f, 194.6972f, 194.9863f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {7, {599, 899, 1099, 1499, 1699, 2099, 2499, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {194.8459f, 195.8389f, 195.3127f, 194.6972f, 194.9863f, 195.2783f, 195.5470f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
  {0, {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, {0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f, 0.0000f}},
};

#define AT_K 6
static const float AT_PADRAO[AT_K - 1] = {0.199818f, 0.133816f, 0.266941f, 0.133150f, 0.266274f};
#define AT_THETA 19.484587f
#define AT_PICO_TIPICO 194.8459f

struct AtDecisao { bool tem_margem; bool aceita; float margem; };
static const AtDecisao AT_DEC[AT_N_TESTES] = {
  {true, true, 0.10460f}, /* igual_com_jitter */
  {true, true, 0.11927f}, /* mais_lento_x1_25 */
  {true, true, 0.11927f}, /* mais_rapido_x0_8 */
  {true, false, -0.27691f}, /* ritmo_diferente */
  {false, false, 0.00000f}, /* cinco_batidas */
  {false, false, 0.00000f}, /* sete_batidas */
  {false, false, 0.00000f}, /* so_ruido */
};

#define AT_CHAVE_HEX "030a11181f262d343b424950575e656c737a81888f969da4abb2b9c0c7ced5dc"
static const char AT_HMAC_MSG[] = "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}";
static const char AT_HMAC_ESP[] = "104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2f";

struct AtCmd { const char* nome; const char* msg; int64_t agora; uint32_t ultimo; const char* motivo; };
static const AtCmd AT_CMD[14] = {
  {"ok_abrir", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2f", 1764500000LL, 56u, "ok"},
  {"ok_cadastrar", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:58,\042e\042:1764500000,\042c\042:\042cadastrar\042,\042u\042:\042familiar\042}|d5fe246086f8e3cab8c18f2628a58a77a0aa9cc9a3407c266b8d7102ab822194", 1764500000LL, 57u, "ok"},
  {"mac_errado", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be20", 1764500000LL, 56u, "mac"},
  {"mac_maiusculo", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104EF9E1F9DFE98207304343A325316841D22D745C91D0B25D4812BE6307BE2F", 1764500000LL, 56u, "mac"},
  {"sem_separador", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}", 1764500000LL, 56u, "formato"},
  {"mac_curto", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2", 1764500000LL, 56u, "formato"},
  {"campo_extra", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042,\042x\042:1}|de6ee11a5c4b88a430bd0e59aae6974e3d8fbf14fdbe94f9ed11cba44cdb36a8", 1764500000LL, 56u, "json"},
  {"d_errado", "{\042v\042:1,\042d\042:\042porta2\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|facd85e8e1f02955d2cb7703358f23e402d49cf1bfd21726c75c5a2676614191", 1764500000LL, 56u, "json"},
  {"janela_31s", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764499969,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|29465b074aa86c4d211552e45b13ddf95f7ae508f845f4abfea371b0bcdad588", 1764500000LL, 56u, "janela"},
  {"janela_30s_ok", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764499970,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|a1bd2db41a75b8ec502bd8e3bd899899613b84a476a74bb88e0ccee4503ec945", 1764500000LL, 56u, "ok"},
  {"repeticao", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2f", 1764500000LL, 57u, "repeticao"},
  {"relogio_nao_sincronizado", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2f", -1LL, 56u, "janela"},
  {"comando_desconhecido", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042apagar\042,\042u\042:\042familiar\042}|04c6af3b44b71b04c7b8894deb9eb57d6cb483b37f0962115ff038de89e2e9f4", 1764500000LL, 56u, "json"},
  {"acima_de_512", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042c\042:\042abrir\042,\042u\042:\042familiar\042}|104ef9e1f9dfe98207304343a325316841d22d745c91d0b25d4812be6307be2fxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", 1764500000LL, 56u, "formato"},
};
#define AT_N_CMD 14

struct AtEvento { uint32_t seq; uint8_t origem, resultado, n; bool tem_m; float m; int64_t idade_us; const char* corpo; const char* msg; };
#define AT_EV_AGORA_UNIX 1764500000LL
static const AtEvento AT_EV[7] = {
  {1234u, 0, 0, 6, true, 0.043000f, 200000LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:1234,\042e\042:1764500000,\042t\042:1764500000,\042o\042:\042batida\042,\042r\042:\042aceito\042,\042n\042:6,\042m\042:0.043,\042q\042:0}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:1234,\042e\042:1764500000,\042t\042:1764500000,\042o\042:\042batida\042,\042r\042:\042aceito\042,\042n\042:6,\042m\042:0.043,\042q\042:0}|6b1bf1a2a4dc8769e4943b03e5421b834256b720b6f7a6e4e3a22a32ace07c8c"},
  {1235u, 0, 1, 6, true, -0.000400f, 0LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:1235,\042e\042:1764500000,\042t\042:1764500000,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:6,\042m\042:0.000,\042q\042:0}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:1235,\042e\042:1764500000,\042t\042:1764500000,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:6,\042m\042:0.000,\042q\042:0}|a36f930f3fdaa0bbe63633ff9c3dfb9939fc9462746083c4bcdd62edcd9813c2"},
  {57u, 1, 0, 0, false, 0.000000f, 7000000LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042t\042:1764499993,\042o\042:\042painel\042,\042r\042:\042aceito\042,\042n\042:0,\042m\042:null,\042q\042:1}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:57,\042e\042:1764500000,\042t\042:1764499993,\042o\042:\042painel\042,\042r\042:\042aceito\042,\042n\042:0,\042m\042:null,\042q\042:1}|062114d4ac5bfcca8fdee92724347d0cfeb13214d0f8188dd1222b989bf20840"},
  {58u, 2, 3, 6, false, 0.000000f, 1500000LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:58,\042e\042:1764500000,\042t\042:1764499999,\042o\042:\042serial\042,\042r\042:\042cadastro\042,\042n\042:6,\042m\042:null,\042q\042:0}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:58,\042e\042:1764500000,\042t\042:1764499999,\042o\042:\042serial\042,\042r\042:\042cadastro\042,\042n\042:6,\042m\042:null,\042q\042:0}|e6188fdcfa133d4b056577bcbcf2e5c708696d62c1c79bfe9241eba12a0f4d82"},
  {59u, 0, 2, 3, false, 0.000000f, 5000000LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:59,\042e\042:1764500000,\042t\042:1764499995,\042o\042:\042batida\042,\042r\042:\042bloqueado\042,\042n\042:3,\042m\042:null,\042q\042:0}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:59,\042e\042:1764500000,\042t\042:1764499995,\042o\042:\042batida\042,\042r\042:\042bloqueado\042,\042n\042:3,\042m\042:null,\042q\042:0}|470cb77592d4738ff373822df4d59a387c4d67d1b5cb69b98ae0170bdb2476a1"},
  {4294967295u, 0, 1, 5, false, 0.000000f, 5000001LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:4294967295,\042e\042:1764500000,\042t\042:1764499995,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:5,\042m\042:null,\042q\042:1}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:4294967295,\042e\042:1764500000,\042t\042:1764499995,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:5,\042m\042:null,\042q\042:1}|94cec7d462696940fc11f7c149ae336ccea7ef94fd41dd7f31de7a15d5007119"},
  {60u, 0, 1, 7, true, -0.246800f, 12345678LL, "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:60,\042e\042:1764500000,\042t\042:1764499988,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:7,\042m\042:-0.247,\042q\042:1}", "{\042v\042:1,\042d\042:\042porta1\042,\042s\042:60,\042e\042:1764500000,\042t\042:1764499988,\042o\042:\042batida\042,\042r\042:\042rejeitado\042,\042n\042:7,\042m\042:-0.247,\042q\042:1}|c933bf9869fa51a99ff64279757b6108375377279a3cfe67b9170184370b6bda"},
};
#define AT_N_EV 7

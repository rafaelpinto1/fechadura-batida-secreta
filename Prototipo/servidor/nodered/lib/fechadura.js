'use strict';
/*
 * Logica do servidor da fechadura (PROTOCOLO.md, Secoes 4, 5, 8.3, 8.4 e 8.5).
 *
 * Modulo Node comum: NAO depende do Node-RED. Os nos de funcao so chamam o objeto devolvido por criar().
 * O acesso ao banco passa por um objeto com query(texto, parametros) (compativel com pg.Pool), sempre com consultas
 * parametrizadas (as consultas ficam em SQL, abaixo).
 *
 * As regras do verificador reproduzem, na mesma ordem e com o mesmo resultado, ferramentas/protocolo.py:
 *   formato, mac, json, janela, repeticao.
 */
const crypto = require('node:crypto');
const { promisify } = require('node:util');

const scryptAsync = promisify(crypto.scrypt);

// ---------------------------------------------------------------------------------------------------------------------
// Constantes do contrato
// ---------------------------------------------------------------------------------------------------------------------
const VERSAO = 1;
const TAMANHO_MAXIMO = 512;
const TAMANHO_MAC = 64;
const JANELA_S = 30;
const SEQ_MIN = 1;
const SEQ_MAX = 4294967295;
const BATIDAS_MAX = 16;
const ORIGENS = ['batida', 'painel', 'serial'];
const RESULTADOS = ['aceito', 'rejeitado', 'bloqueado', 'cadastro'];
const TIPOS_COMANDO = ['abrir', 'cadastrar'];
const ESTADOS = ['trancada', 'aberta', 'bloqueada', 'offline'];
const CAMPOS_EVENTO = ['v', 'd', 's', 'e', 't', 'o', 'r', 'n', 'm', 'q'];
const CAMPOS_COMANDO = ['v', 'd', 's', 'e', 'c', 'u'];
const CAMPOS_TELEMETRIA = ['v', 'd', 't', 'up', 'pico', 'fundo', 'rssi', 'heap', 'fila', 'perdidas'];
const PREFIXO_TOPICO = 'casa/porta/';
const NOMES_TOPICO = ['evento', 'estado', 'telemetria', 'comando'];
const ESPERA_COMANDO_S = 90;          // Secao 4.2: resolucao do comando em ate 90 s
const T_MAXIMO = 4102444800;          // 01/01/2100: limite de sanidade para t (nao esta no contrato)
const ERROS_PARA_ESPERA = 5;          // Secao 8.4
const ESPERA_AUTENTICACAO_S = 60;
const LIMITE_PADRAO = 50;
const LIMITE_MAXIMO = 500;
const DIAS_PADRAO = 7;
const DIAS_MAXIMO = 365;

const RE_ID_PORTA = /^[a-z0-9_-]{1,24}$/;
const RE_USUARIO_PAINEL = /^[a-z0-9_.-]{1,24}$/;
const RE_CHAVE_HEX = /^[0-9a-fA-F]{64}$/;

function idValido(texto) {
  return typeof texto === 'string' && RE_ID_PORTA.test(texto);
}

function usuarioPainelValido(texto) {
  return typeof texto === 'string' && RE_USUARIO_PAINEL.test(texto);
}

// ---------------------------------------------------------------------------------------------------------------------
// Consultas (todas parametrizadas)
// ---------------------------------------------------------------------------------------------------------------------
const SQL = Object.freeze({
  seqPorta: 'SELECT ultimo_seq_evento FROM porta WHERE id = $1::text',

  // Reserva o numero de sequencia e grava o evento em um unico comando: atomico mesmo com mensagens concorrentes.
  gravarEvento:
    'WITH reserva AS (' +
    ' UPDATE porta SET ultimo_seq_evento = $2::bigint WHERE id = $1::text AND ultimo_seq_evento < $2::bigint RETURNING id' +
    ') ' +
    'INSERT INTO evento_acesso (porta_id, seq, origem, resultado, n_batidas, margem, na_fila, horario_dispositivo, horario_envio) ' +
    'SELECT id, $2::bigint, $3::text, $4::text, $5::smallint, $6::double precision, $7::boolean, ' +
    'to_timestamp($8::double precision), to_timestamp($9::double precision) FROM reserva RETURNING id',

  // Qualquer mensagem aceita atualiza ultimo_sinal.
  sinal:
    "INSERT INTO estado_porta (porta_id, estado, atualizado_em, ultimo_sinal) " +
    "SELECT id, 'offline', now(), now() FROM porta WHERE id = $1::text " +
    'ON CONFLICT (porta_id) DO UPDATE SET ultimo_sinal = now()',

  // O estado "offline" (Last Will) vem do broker, nao da porta: nao conta como sinal.
  estado:
    'INSERT INTO estado_porta (porta_id, estado, atualizado_em, ultimo_sinal) ' +
    "SELECT id, $2::text, now(), CASE WHEN $2::text = 'offline' THEN NULL ELSE now() END FROM porta WHERE id = $1::text " +
    'ON CONFLICT (porta_id) DO UPDATE SET estado = EXCLUDED.estado, atualizado_em = now(), ' +
    "ultimo_sinal = CASE WHEN EXCLUDED.estado = 'offline' THEN estado_porta.ultimo_sinal ELSE now() END",

  telemetria:
    'INSERT INTO telemetria (porta_id, horario_dispositivo, uptime_s, pico, fundo, rssi, heap, fila, perdidas) ' +
    'SELECT id, to_timestamp($2::double precision), $3::bigint, $4::bigint, $5::double precision, $6::integer, ' +
    '$7::bigint, $8::bigint, $9::bigint FROM porta WHERE id = $1::text RETURNING id',

  criarComando:
    'INSERT INTO comando (porta_id, usuario, tipo) SELECT id, $2::text, $3::text FROM porta WHERE id = $1::text ' +
    'RETURNING id',

  resolverComando:
    'UPDATE comando SET situacao = $2::text, resolvido_em = now() WHERE id = (' +
    "SELECT id FROM comando WHERE porta_id = $1::text AND situacao = 'enviado' " +
    "AND criado_em > now() - interval '90 seconds' ORDER BY id LIMIT 1)",

  expirarComandos:
    "UPDATE comando SET situacao = 'expirado', resolvido_em = now() " +
    "WHERE situacao = 'enviado' AND criado_em <= now() - interval '90 seconds'",

  limparTelemetria: 'SELECT limpar_telemetria() AS apagadas',

  rejeitar:
    'INSERT INTO mensagem_rejeitada (porta_id, topico, motivo, tamanho) VALUES ($1::text, $2::text, $3::text, $4::integer)',

  usuario: 'SELECT nome, papel, senha_hash FROM usuario WHERE nome = $1::text',

  portas:
    'SELECT p.id, p.descricao, e.estado, e.atualizado_em, e.ultimo_sinal ' +
    'FROM porta p LEFT JOIN estado_porta e ON e.porta_id = p.id ORDER BY p.id',

  eventos:
    'SELECT porta_id AS porta, seq::float8 AS seq, origem, resultado, n_batidas, margem, na_fila, ' +
    'horario_dispositivo, recebido_em FROM evento_acesso WHERE ($1::text IS NULL OR porta_id = $1::text) ' +
    'ORDER BY horario_dispositivo DESC, id DESC LIMIT $2::integer',

  resumo:
    "SELECT to_char((horario_dispositivo AT TIME ZONE $3::text)::date, 'YYYY-MM-DD') AS dia, resultado, " +
    'count(*)::integer AS quantidade, coalesce(sum(margem), 0)::float8 AS soma_margem, count(margem)::integer AS n_margem ' +
    "FROM evento_acesso WHERE ($1::text IS NULL OR porta_id = $1::text) AND origem <> 'painel' " +
    "AND horario_dispositivo >= now() - make_interval(days => $2::integer) GROUP BY 1, 2 ORDER BY 1 DESC, 2",
});

// ---------------------------------------------------------------------------------------------------------------------
// Tópicos e assinatura (Secoes 3 e 4)
// ---------------------------------------------------------------------------------------------------------------------
function topico(idPorta, nome) {
  if (!idValido(idPorta)) throw new Error(`id de porta invalido: ${idPorta}`);
  if (!NOMES_TOPICO.includes(nome)) throw new Error(`nome de topico invalido: ${nome}`);
  return `${PREFIXO_TOPICO}${idPorta}/${nome}`;
}

/** Devolve [id, nome] de casa/porta/{id}/{nome}; null se nao for desse formato (o id nao e conferido). */
function separarTopico(texto) {
  if (typeof texto !== 'string' || !texto.startsWith(PREFIXO_TOPICO)) return null;
  const partes = texto.slice(PREFIXO_TOPICO.length).split('/');
  if (partes.length !== 2 || partes[0] === '' || !NOMES_TOPICO.includes(partes[1])) return null;
  return [partes[0], partes[1]];
}

function chaveDeHex(texto) {
  if (typeof texto !== 'string' || !RE_CHAVE_HEX.test(texto.trim())) {
    throw new Error('a chave tem de ter exatamente 64 caracteres hexadecimais');
  }
  return Buffer.from(texto.trim(), 'hex');
}

function paraBuffer(x) {
  if (Buffer.isBuffer(x)) return x;
  if (x instanceof Uint8Array) return Buffer.from(x);
  if (typeof x === 'string') return Buffer.from(x, 'utf8');
  throw new TypeError('a mensagem tem de ser bytes: o HMAC e calculado sobre os bytes recebidos');
}

/** HMAC-SHA256 dos bytes do corpo, em hexadecimal minusculo (64 caracteres). */
function calcularMac(chave, corpo) {
  return crypto.createHmac('sha256', chave).update(paraBuffer(corpo)).digest('hex');
}

/** <corpo>|<mac>. Recusa montar mensagem maior que 512 bytes. */
function assinar(chave, corpo) {
  const c = paraBuffer(corpo);
  const mensagem = Buffer.concat([c, Buffer.from('|', 'ascii'), Buffer.from(calcularMac(chave, c), 'ascii')]);
  if (mensagem.length > TAMANHO_MAXIMO) {
    throw new Error(`mensagem com ${mensagem.length} bytes: o maximo e ${TAMANHO_MAXIMO}`);
  }
  return mensagem;
}

/** Corpo de comando da Secao 4.2, na ordem do exemplo do contrato. */
function montarCorpoComando({ d, s, e, c, u }) {
  if (!idValido(d)) throw new Error(`d invalido: ${d}`);
  if (!Number.isSafeInteger(s) || s < 1) throw new Error(`s tem de ser um inteiro positivo: ${s}`);
  if (!Number.isSafeInteger(e)) throw new Error('e tem de ser inteiro (segundos Unix)');
  if (!TIPOS_COMANDO.includes(c)) throw new Error(`c invalido: ${c}`);
  if (!usuarioPainelValido(u)) throw new Error(`u invalido: ${u}`);
  return Buffer.from(
    `{"v":${VERSAO},"d":${JSON.stringify(d)},"s":${s},"e":${e},"c":${JSON.stringify(c)},"u":${JSON.stringify(u)}}`,
    'utf8',
  );
}

function montarComando(chave, campos) {
  return assinar(chave, montarCorpoComando(campos));
}

// ---------------------------------------------------------------------------------------------------------------------
// Verificador (Secoes 4.1 e 4.2)
// ---------------------------------------------------------------------------------------------------------------------
function veredito(ok, motivo, corpo, detalhe) {
  return { ok, motivo, corpo: corpo || null, detalhe: detalhe || '' };
}

function ehHex(byte) {
  return (byte >= 0x30 && byte <= 0x39) || (byte >= 0x41 && byte <= 0x46) || (byte >= 0x61 && byte <= 0x66);
}

/** Regras 1 (formato) e 2 (mac). Devolve [rejeicao ou null, corpo]. */
function etapasFormatoEMac(mensagem, chave) {
  const m = paraBuffer(mensagem);
  if (m.length > TAMANHO_MAXIMO) return [veredito(false, 'formato', null, `${m.length} bytes: acima de ${TAMANHO_MAXIMO}`), null];
  const i = m.lastIndexOf(0x7c); // separa no ULTIMO "|"
  if (i < 0) return [veredito(false, 'formato', null, 'sem o separador "|"'), null];
  const corpo = m.subarray(0, i);
  const mac = m.subarray(i + 1);
  if (mac.length !== TAMANHO_MAC || !mac.every(ehHex)) {
    return [veredito(false, 'formato', null, `mac sem ${TAMANHO_MAC} caracteres hexadecimais`), null];
  }
  if (!chave) return [veredito(false, 'mac', null, 'nao ha chave para esta porta'), corpo];
  const esperado = Buffer.from(calcularMac(chave, corpo), 'ascii');
  if (!crypto.timingSafeEqual(esperado, mac)) return [veredito(false, 'mac', null, 'HMAC diferente do calculado'), corpo];
  return [null, corpo];
}

/** So depois do HMAC: bytes -> objeto JSON. Devolve [objeto ou null, detalhe]. */
function lerObjeto(corpo) {
  let texto;
  try {
    texto = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(corpo);
  } catch {
    return [null, 'corpo nao e UTF-8'];
  }
  let objeto;
  try {
    objeto = JSON.parse(texto);
  } catch (erro) {
    return [null, `corpo nao e JSON: ${erro.message}`];
  }
  if (objeto === null || typeof objeto !== 'object' || Array.isArray(objeto)) {
    return [null, 'o corpo nao e um objeto JSON'];
  }
  return [objeto, ''];
}

function ehNumero(valor) {
  return typeof valor === 'number' && Number.isFinite(valor);
}

/** Numero JSON de valor inteiro (1, 1.0, 1e0); null caso contrario. */
function valorInteiro(valor) {
  return ehNumero(valor) && Number.isInteger(valor) ? valor : null;
}

function conferirCampos(objeto, campos) {
  const tem = (c) => Object.prototype.hasOwnProperty.call(objeto, c);
  const faltando = campos.filter((c) => !tem(c));
  if (faltando.length) return `falta o campo ${faltando.join(', ')}`;
  const sobrando = Object.keys(objeto).filter((c) => !campos.includes(c)).sort();
  if (sobrando.length) return `campo desconhecido: ${sobrando.join(', ')}`;
  return '';
}

function conferirEvento(objeto, idTopico) {
  const problema = conferirCampos(objeto, CAMPOS_EVENTO);
  if (problema) return [null, problema];
  const v = valorInteiro(objeto.v);
  const s = valorInteiro(objeto.s);
  const e = valorInteiro(objeto.e);
  const t = valorInteiro(objeto.t);
  const n = valorInteiro(objeto.n);
  const q = valorInteiro(objeto.q);
  const { d, o, r, m } = objeto;
  if (v !== VERSAO) return [null, 'v diferente de 1'];
  if (typeof d !== 'string' || d !== idTopico) return [null, 'd diferente do id do topico'];
  if (s === null || s < SEQ_MIN || s > SEQ_MAX) return [null, `s fora da faixa ${SEQ_MIN} a ${SEQ_MAX}`];
  if (e === null) return [null, 'e nao e inteiro'];
  if (t === null) return [null, 't nao e inteiro'];
  if (typeof o !== 'string' || !ORIGENS.includes(o)) return [null, 'o fora da lista'];
  if (typeof r !== 'string' || !RESULTADOS.includes(r)) return [null, 'r fora da lista'];
  if (n === null || n < 0 || n > BATIDAS_MAX) return [null, `n fora da faixa 0 a ${BATIDAS_MAX}`];
  if (m !== null && !ehNumero(m)) return [null, 'm nao e numero nem null'];
  if (q !== 0 && q !== 1) return [null, 'q diferente de 0 e de 1'];
  return [{ v, d, s, e, t, o, r, n, m, q }, ''];
}

function conferirComando(objeto, idPorta) {
  const problema = conferirCampos(objeto, CAMPOS_COMANDO);
  if (problema) return [null, problema];
  const v = valorInteiro(objeto.v);
  const s = valorInteiro(objeto.s);
  const e = valorInteiro(objeto.e);
  const { d, c, u } = objeto;
  if (v !== VERSAO) return [null, 'v diferente de 1'];
  if (typeof d !== 'string' || d !== idPorta) return [null, 'd diferente do id da porta'];
  if (s === null) return [null, 's nao e inteiro'];
  if (e === null) return [null, 'e nao e inteiro'];
  if (typeof c !== 'string' || !TIPOS_COMANDO.includes(c)) return [null, 'c fora da lista'];
  if (typeof u !== 'string') return [null, 'u nao e texto'];
  return [{ v, d, s, e, c, u }, ''];
}

/**
 * Regras do verificador de eventos (aplicacao), na ordem do contrato.
 * chave: Buffer da chave da porta do TOPICO (ou null); idTopico: o {id} do topico; agora: segundos Unix;
 * ultimoSeq: ultimo "s" aceito dessa porta (0 se ainda nao houve).
 */
function verificarEvento(mensagem, chave, idTopico, agora, ultimoSeq) {
  const [rejeicao, corpo] = etapasFormatoEMac(mensagem, chave);
  if (rejeicao) return rejeicao;
  const [objeto, detalhe] = lerObjeto(corpo);
  if (!objeto) return veredito(false, 'json', null, detalhe);
  const [campos, problema] = conferirEvento(objeto, idTopico);
  if (!campos) return veredito(false, 'json', null, problema);
  if (Math.abs(agora - campos.e) > JANELA_S) {
    return veredito(false, 'janela', campos, `e a ${Math.round(agora - campos.e)} s do relogio do verificador`);
  }
  if (campos.s <= ultimoSeq) {
    return veredito(false, 'repeticao', campos, `s = ${campos.s} nao e maior que o ultimo aceito (${ultimoSeq})`);
  }
  return veredito(true, 'ok', campos, '');
}

/** Regras da porta para um comando (usadas pelos testes e pelo simulador); agora = null: relogio nao sincronizado. */
function verificarComando(mensagem, chave, idPorta, agora, ultimoSeq) {
  const [rejeicao, corpo] = etapasFormatoEMac(mensagem, chave);
  if (rejeicao) return rejeicao;
  const [objeto, detalhe] = lerObjeto(corpo);
  if (!objeto) return veredito(false, 'json', null, detalhe);
  const [campos, problema] = conferirComando(objeto, idPorta);
  if (!campos) return veredito(false, 'json', null, problema);
  if (agora === null || agora === undefined) return veredito(false, 'janela', campos, 'relogio nao sincronizado');
  if (Math.abs(agora - campos.e) > JANELA_S) {
    return veredito(false, 'janela', campos, `e a ${Math.round(agora - campos.e)} s do relogio da porta`);
  }
  if (campos.s <= ultimoSeq) {
    return veredito(false, 'repeticao', campos, `s = ${campos.s} nao e maior que o ultimo aceito (${ultimoSeq})`);
  }
  return veredito(true, 'ok', campos, '');
}

/** Telemetria (Secao 5.2): objeto JSON com os dez campos numericos e d igual ao id do topico. */
function conferirTelemetria(carga, idTopico) {
  const [objeto, detalhe] = lerObjeto(paraBuffer(carga));
  if (!objeto) return [null, detalhe];
  const problema = conferirCampos(objeto, CAMPOS_TELEMETRIA);
  if (problema) return [null, problema];
  if (valorInteiro(objeto.v) !== VERSAO) return [null, 'v diferente de 1'];
  if (objeto.d !== idTopico) return [null, 'd diferente do id do topico'];
  for (const nome of ['t', 'up', 'pico', 'rssi', 'heap', 'fila', 'perdidas']) {
    const x = valorInteiro(objeto[nome]);
    if (x === null || !Number.isSafeInteger(x)) return [null, `${nome} nao e inteiro`];
  }
  if (!ehNumero(objeto.fundo)) return [null, 'fundo nao e numero'];
  return [objeto, ''];
}

// ---------------------------------------------------------------------------------------------------------------------
// Senha do painel (Secao 8.2): scrypt$16384$8$1$<sal base64>$<hash base64>
// ---------------------------------------------------------------------------------------------------------------------
const SCRYPT_N = 16384;
const SCRYPT_R = 8;
const SCRYPT_P = 1;
const SCRYPT_SAL = 16;
const SCRYPT_SAIDA = 32;
const SENHA_MAX_BYTES = 256;
const SCRYPT_MAXMEM = 64 * 1024 * 1024;

async function hashSenha(senha, sal) {
  const s = sal || crypto.randomBytes(SCRYPT_SAL);
  const h = await scryptAsync(Buffer.from(String(senha), 'utf8'), s, SCRYPT_SAIDA, {
    N: SCRYPT_N, r: SCRYPT_R, p: SCRYPT_P, maxmem: SCRYPT_MAXMEM,
  });
  return `scrypt$${SCRYPT_N}$${SCRYPT_R}$${SCRYPT_P}$${s.toString('base64')}$${h.toString('base64')}`;
}

/** Confere a senha contra o hash armazenado, em tempo constante. Formato invalido: falso. */
async function verificarSenha(senha, armazenado) {
  if (typeof senha !== 'string' || typeof armazenado !== 'string') return false;
  const senhaBytes = Buffer.from(senha, 'utf8');
  if (senhaBytes.length > SENHA_MAX_BYTES) return false;
  const partes = armazenado.split('$');
  if (partes.length !== 6 || partes[0] !== 'scrypt') return false;
  const N = Number(partes[1]);
  const r = Number(partes[2]);
  const p = Number(partes[3]);
  if (!Number.isInteger(N) || !Number.isInteger(r) || !Number.isInteger(p)) return false;
  if (N < 2 || N > 65536 || (N & (N - 1)) !== 0 || r < 1 || r > 16 || p < 1 || p > 4) return false;
  const sal = Buffer.from(partes[4], 'base64');
  const esperado = Buffer.from(partes[5], 'base64');
  if (sal.length < 8 || esperado.length < 16 || esperado.length > 64) return false;
  const h = await scryptAsync(senhaBytes, sal, esperado.length, { N, r, p, maxmem: SCRYPT_MAXMEM });
  return crypto.timingSafeEqual(h, esperado);
}

/** Cinco erros seguidos de uma mesma chave (usuario ou endereco): espera de 60 s. */
class LimiteErros {
  constructor(maximo = ERROS_PARA_ESPERA, esperaS = ESPERA_AUTENTICACAO_S, capacidade = 10000) {
    this.maximo = maximo;
    this.esperaS = esperaS;
    this.capacidade = capacidade;
    this.mapa = new Map();
  }

  /** Segundos que faltam para a chave poder tentar de novo (0 se livre). */
  espera(chave, agora) {
    const x = this.mapa.get(chave);
    if (!x || x.ate <= agora) return 0;
    return Math.ceil(x.ate - agora);
  }

  falha(chave, agora) {
    this._limpar(agora);
    let x = this.mapa.get(chave);
    if (!x || x.ate <= agora && x.ate !== 0) x = { erros: 0, ate: 0, visto: agora };
    x.erros += 1;
    x.visto = agora;
    if (x.erros >= this.maximo) {
      x.ate = agora + this.esperaS;
      x.erros = 0;
    }
    this.mapa.set(chave, x);
  }

  zerar(chave) {
    this.mapa.delete(chave);
  }

  _limpar(agora) {
    if (this.mapa.size < this.capacidade) return;
    for (const [k, x] of this.mapa) {
      if (x.ate <= agora && agora - x.visto > 600) this.mapa.delete(k);
    }
    if (this.mapa.size >= this.capacidade) this.mapa.clear();
  }
}

function lerBasic(cabecalho) {
  if (typeof cabecalho !== 'string') return null;
  const m = /^basic +([A-Za-z0-9+/=_-]+)$/i.exec(cabecalho.trim());
  if (!m) return null;
  let texto;
  try {
    texto = new TextDecoder('utf-8', { fatal: true }).decode(Buffer.from(m[1], 'base64'));
  } catch {
    return null;
  }
  const i = texto.indexOf(':');
  if (i < 0) return null;
  return { usuario: texto.slice(0, i), senha: texto.slice(i + 1) };
}

// ---------------------------------------------------------------------------------------------------------------------
// Servico
// ---------------------------------------------------------------------------------------------------------------------
function normalizarChaves(chaves) {
  const mapa = new Map();
  const entradas = chaves instanceof Map ? [...chaves.entries()] : Object.entries(chaves || {});
  for (const [id, valor] of entradas) {
    if (!idValido(id)) throw new Error(`id de porta invalido nas chaves: ${id}`);
    mapa.set(id, Buffer.isBuffer(valor) ? valor : chaveDeHex(valor));
  }
  return mapa;
}

function sha256Base64(texto) {
  return crypto.createHash('sha256').update(texto, 'utf8').digest('base64');
}

/** CSP do painel: so o proprio endereco, com o script e o estilo embutidos autorizados pelo hash. */
function calcularCsp(html) {
  const hashes = (marca) =>
    [...html.matchAll(new RegExp(`<${marca}[^>]*>([\\s\\S]*?)</${marca}>`, 'gi'))].map(
      (m) => `'sha256-${sha256Base64(m[1])}'`,
    );
  const script = hashes('script').join(' ');
  const estilo = hashes('style').join(' ');
  return (
    "default-src 'none'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; " +
    `frame-ancestors 'none'; script-src ${script || "'none'"}; style-src ${estilo || "'none'"}`
  );
}

function criar(opcoes) {
  const db = opcoes.db;
  if (!db || typeof db.query !== 'function') throw new Error('db com query(texto, parametros) e obrigatorio');
  const relogio = opcoes.relogio || (() => Date.now() / 1000);
  const chaves = normalizarChaves(opcoes.chaves);
  const fuso = opcoes.fuso || 'America/Sao_Paulo';
  const registrar = opcoes.registrar || (() => {});
  const painelHtml = opcoes.painelHtml || '';
  const csp = calcularCsp(painelHtml);
  const limite = opcoes.limite || new LimiteErros();
  let hashFalso = null; // gasta o mesmo tempo quando o usuario nao existe

  async function rejeitar(idTopico, nomeTopico, motivo, tamanho, detalhe) {
    registrar(`mensagem rejeitada (${motivo}) em ${nomeTopico}${detalhe ? ': ' + detalhe : ''}`);
    await db.query(SQL.rejeitar, [String(idTopico).slice(0, 64), String(nomeTopico).slice(0, 200), motivo, tamanho]);
    return { ok: false, motivo, detalhe: detalhe || '' };
  }

  // --- Mensagens vindas do broker --------------------------------------------------------------------------------
  async function tratarEvento(id, payload, topicoCompleto) {
    const nomeTopico = topicoCompleto || `${PREFIXO_TOPICO}${id}/evento`;
    const dados = paraBuffer(payload);
    const agora = relogio();
    const chave = chaves.get(id) || null;
    const linha = await db.query(SQL.seqPorta, [id]);
    const existe = linha.rows.length > 0;
    const ultimo = existe ? Number(linha.rows[0].ultimo_seq_evento) : 0;
    const v = verificarEvento(dados, chave, id, agora, ultimo);
    if (!v.ok) return rejeitar(id, nomeTopico, v.motivo, dados.length, v.detalhe);
    const c = v.corpo;
    if (c.t < 0 || c.t > T_MAXIMO) return rejeitar(id, nomeTopico, 'json', dados.length, 't fora de 0 a 01/01/2100');
    if (!existe) return rejeitar(id, nomeTopico, 'porta_desconhecida', dados.length, 'porta sem linha no banco');
    const gravado = await db.query(SQL.gravarEvento, [id, c.s, c.o, c.r, c.n, c.m, c.q === 1, c.t, c.e]);
    if (gravado.rowCount === 0) {
      return rejeitar(id, nomeTopico, 'repeticao', dados.length, 'outro evento com s maior foi gravado antes');
    }
    await db.query(SQL.sinal, [id]);
    if (c.o === 'painel') {
      const situacao = c.r === 'aceito' || c.r === 'cadastro' ? 'confirmado' : 'rejeitado';
      await db.query(SQL.resolverComando, [id, situacao]);
    }
    return { ok: true, motivo: 'ok', corpo: c };
  }

  async function tratarEstado(id, payload, topicoCompleto) {
    const nomeTopico = topicoCompleto || `${PREFIXO_TOPICO}${id}/estado`;
    const dados = paraBuffer(payload);
    const texto = dados.toString('utf8');
    if (!chaves.has(id)) return rejeitar(id, nomeTopico, 'porta_desconhecida', dados.length, 'porta sem chave');
    if (!ESTADOS.includes(texto)) return rejeitar(id, nomeTopico, 'estado', dados.length, 'texto fora da lista');
    const r = await db.query(SQL.estado, [id, texto]);
    if (r.rowCount === 0) return rejeitar(id, nomeTopico, 'porta_desconhecida', dados.length, 'porta sem linha no banco');
    return { ok: true, motivo: 'ok', estado: texto };
  }

  async function tratarTelemetria(id, payload, topicoCompleto) {
    const nomeTopico = topicoCompleto || `${PREFIXO_TOPICO}${id}/telemetria`;
    const dados = paraBuffer(payload);
    if (!chaves.has(id)) return rejeitar(id, nomeTopico, 'porta_desconhecida', dados.length, 'porta sem chave');
    const [c, problema] = conferirTelemetria(dados, id);
    if (!c) return rejeitar(id, nomeTopico, 'json', dados.length, problema);
    if (c.t < 0 || c.t > T_MAXIMO) return rejeitar(id, nomeTopico, 'json', dados.length, 't fora de 0 a 01/01/2100');
    const r = await db.query(SQL.telemetria, [id, c.t, c.up, c.pico, c.fundo, c.rssi, c.heap, c.fila, c.perdidas]);
    if (r.rowCount === 0) return rejeitar(id, nomeTopico, 'porta_desconhecida', dados.length, 'porta sem linha no banco');
    await db.query(SQL.sinal, [id]);
    return { ok: true, motivo: 'ok' };
  }

  /** Ponto de entrada das mensagens MQTT: encaminha pelo nome do topico. */
  async function tratarMensagem(nomeTopico, payload) {
    const partes = separarTopico(nomeTopico);
    if (!partes) return { ok: false, motivo: 'topico', detalhe: 'topico fora do formato casa/porta/{id}/{nome}' };
    const [id, nome] = partes;
    if (nome === 'evento') return tratarEvento(id, payload, nomeTopico);
    if (nome === 'estado') return tratarEstado(id, payload, nomeTopico);
    if (nome === 'telemetria') return tratarTelemetria(id, payload, nomeTopico);
    return { ok: false, motivo: 'ignorado', detalhe: 'a aplicacao nao assina comando' };
  }

  // --- Comandos --------------------------------------------------------------------------------------------------
  /** Cria a linha em comando e devolve {topico, payload (assinado), qos, retain, seq}; null se a porta nao existe. */
  async function criarComando(idPorta, tipo, usuario) {
    if (!idValido(idPorta)) throw new Error('id de porta invalido');
    if (!TIPOS_COMANDO.includes(tipo)) throw new Error('tipo de comando invalido');
    if (!usuarioPainelValido(usuario)) throw new Error('usuario invalido');
    const chave = chaves.get(idPorta);
    if (!chave) return null;
    const r = await db.query(SQL.criarComando, [idPorta, usuario, tipo]);
    if (r.rows.length === 0) return null;
    const seq = Number(r.rows[0].id);
    const corpo = montarCorpoComando({ d: idPorta, s: seq, e: Math.floor(relogio()), c: tipo, u: usuario });
    return { topico: topico(idPorta, 'comando'), payload: assinar(chave, corpo), qos: 1, retain: false, seq };
  }

  async function expirarComandos() {
    const r = await db.query(SQL.expirarComandos, []);
    return r.rowCount || 0;
  }

  async function limparTelemetria() {
    const r = await db.query(SQL.limparTelemetria, []);
    return r.rows.length ? Number(r.rows[0].apagadas) : 0;
  }

  // --- Autenticacao (HTTP Basic) ----------------------------------------------------------------------------------
  async function autenticar(authorization, ip) {
    const agora = relogio();
    const cred = lerBasic(authorization);
    const chaveIp = `ip:${ip || 'desconhecido'}`;
    const chaveUsuario = cred ? `u:${cred.usuario}` : null;
    const espera = Math.max(limite.espera(chaveIp, agora), chaveUsuario ? limite.espera(chaveUsuario, agora) : 0);
    if (espera > 0) return { ok: false, status: 429, espera };
    if (!cred) return { ok: false, status: 401 };
    let linha = null;
    if (usuarioPainelValido(cred.usuario)) {
      const r = await db.query(SQL.usuario, [cred.usuario]);
      linha = r.rows[0] || null;
    }
    if (!hashFalso) hashFalso = await hashSenha(crypto.randomBytes(16).toString('hex'));
    const confere = await verificarSenha(cred.senha, linha ? linha.senha_hash : hashFalso);
    if (!linha || !confere) {
      limite.falha(chaveIp, agora);
      limite.falha(chaveUsuario, agora);
      return { ok: false, status: 401 };
    }
    limite.zerar(chaveIp);
    limite.zerar(chaveUsuario);
    return { ok: true, usuario: linha.nome, papel: linha.papel };
  }

  // --- API (Secao 8.4) ---------------------------------------------------------------------------------------------
  const CABECALHOS_BASE = {
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
  };

  function json(status, corpo, extra) {
    return {
      status,
      headers: { ...CABECALHOS_BASE, 'Content-Type': 'application/json; charset=utf-8', ...(extra || {}) },
      body: JSON.stringify(corpo),
    };
  }

  function erro(status, mensagem, extra) {
    return json(status, { ok: false, erro: mensagem }, extra);
  }

  function primeiro(valor) {
    return Array.isArray(valor) ? valor[0] : valor;
  }

  function lerPorta(query) {
    const p = primeiro(query && query.porta);
    if (p === undefined || p === '') return [null, null];
    if (!idValido(p)) return [null, 'porta invalida'];
    return [p, null];
  }

  function lerInteiro(valor, padrao, minimo, maximo) {
    const x = primeiro(valor);
    if (x === undefined || x === '') return [padrao, null];
    if (typeof x !== 'string' || !/^\d{1,9}$/.test(x)) return [null, 'numero invalido'];
    const n = Number(x);
    if (n < minimo) return [null, 'numero invalido'];
    return [Math.min(n, maximo), null];
  }

  async function rotaPortas() {
    const r = await db.query(SQL.portas, []);
    return json(200, r.rows.map((l) => ({
      id: l.id,
      descricao: l.descricao,
      estado: l.estado || 'offline',
      atualizado_em: l.atualizado_em || null,
      ultimo_sinal: l.ultimo_sinal || null,
    })));
  }

  async function rotaEventos(query) {
    const [porta, e1] = lerPorta(query);
    if (e1) return erro(400, e1);
    const [limiteLinhas, e2] = lerInteiro(query && query.limite, LIMITE_PADRAO, 1, LIMITE_MAXIMO);
    if (e2) return erro(400, 'limite invalido');
    const r = await db.query(SQL.eventos, [porta, limiteLinhas]);
    return json(200, r.rows);
  }

  async function rotaResumo(query) {
    const [porta, e1] = lerPorta(query);
    if (e1) return erro(400, e1);
    const [dias, e2] = lerInteiro(query && query.dias, DIAS_PADRAO, 1, DIAS_MAXIMO);
    if (e2) return erro(400, 'dias invalido');
    const r = await db.query(SQL.resumo, [porta, dias, fuso]);
    const porDia = new Map();
    for (const l of r.rows) {
      let d = porDia.get(l.dia);
      if (!d) {
        d = { dia: l.dia, aceito: 0, rejeitado: 0, bloqueado: 0, cadastro: 0, total: 0, soma: 0, n: 0 };
        porDia.set(l.dia, d);
      }
      if (RESULTADOS.includes(l.resultado)) d[l.resultado] += Number(l.quantidade);
      d.total += Number(l.quantidade);
      d.soma += Number(l.soma_margem);
      d.n += Number(l.n_margem);
    }
    const lista = [...porDia.values()].map((d) => ({
      dia: d.dia, aceito: d.aceito, rejeitado: d.rejeitado, bloqueado: d.bloqueado, cadastro: d.cadastro,
      total: d.total, margem_media: d.n > 0 ? Math.round((d.soma / d.n) * 1000) / 1000 : null,
    }));
    return json(200, lista);
  }

  async function rotaComando(req, usuario) {
    const cab = req.headers || {};
    if (cab['x-requested-with'] !== 'fechadura') return erro(403, 'cabecalho X-Requested-With ausente');
    let corpo = req.corpo;
    if (Buffer.isBuffer(corpo)) corpo = corpo.toString('utf8');
    if (typeof corpo === 'string') {
      try {
        corpo = JSON.parse(corpo);
      } catch {
        return erro(400, 'corpo nao e JSON');
      }
    }
    if (!corpo || typeof corpo !== 'object' || Array.isArray(corpo)) return erro(400, 'corpo tem de ser um objeto');
    const campos = Object.keys(corpo);
    if (campos.length !== 2 || !('porta' in corpo) || !('tipo' in corpo)) return erro(400, 'use {"porta", "tipo"}');
    if (!idValido(corpo.porta)) return erro(400, 'porta invalida');
    if (!TIPOS_COMANDO.includes(corpo.tipo)) return erro(400, 'tipo invalido');
    const c = await criarComando(corpo.porta, corpo.tipo, usuario);
    if (!c) return erro(404, 'porta desconhecida');
    const resposta = json(200, { ok: true, seq: c.seq });
    resposta.publicar = { topic: c.topico, payload: c.payload, qos: c.qos, retain: c.retain };
    return resposta;
  }

  /**
   * req: { metodo, caminho, query, headers (nomes em minusculas), corpo, ip }
   * resposta: { status, headers, body, publicar? } ; publicar = { topic, payload, qos, retain } para o no MQTT.
   */
  async function api(req) {
    const metodo = String(req.metodo || '').toUpperCase();
    const caminho = String(req.caminho || '').split('?')[0];
    const cab = {};
    for (const [k, v] of Object.entries(req.headers || {})) cab[k.toLowerCase()] = v;
    const rotas = {
      '/painel': ['GET'],
      '/api/portas': ['GET'],
      '/api/eventos': ['GET'],
      '/api/resumo': ['GET'],
      '/api/comando': ['POST'],
    };
    const aut = await autenticar(cab.authorization, req.ip);
    if (!aut.ok) {
      if (aut.status === 429) {
        return erro(429, `muitas tentativas erradas: espere ${aut.espera} s`, { 'Retry-After': String(aut.espera) });
      }
      return erro(401, 'credencial ausente ou invalida', {
        'WWW-Authenticate': 'Basic realm="Fechadura", charset="UTF-8"',
      });
    }
    const permitidos = rotas[caminho];
    if (!permitidos) return erro(404, 'caminho desconhecido');
    if (!permitidos.includes(metodo)) return erro(405, 'metodo nao permitido', { Allow: permitidos.join(', ') });
    if (caminho === '/painel') {
      return {
        status: 200,
        headers: { ...CABECALHOS_BASE, 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': csp },
        body: painelHtml,
      };
    }
    if (caminho === '/api/portas') return rotaPortas();
    if (caminho === '/api/eventos') return rotaEventos(req.query);
    if (caminho === '/api/resumo') return rotaResumo(req.query);
    return rotaComando({ headers: cab, corpo: req.corpo }, aut.usuario);
  }

  return {
    tratarMensagem, tratarEvento, tratarEstado, tratarTelemetria,
    criarComando, expirarComandos, limparTelemetria,
    autenticar, api, limite, csp,
  };
}

module.exports = {
  VERSAO, TAMANHO_MAXIMO, JANELA_S, SEQ_MAX, ESPERA_COMANDO_S, ESTADOS, SQL,
  idValido, usuarioPainelValido, topico, separarTopico, chaveDeHex,
  calcularMac, assinar, montarCorpoComando, montarComando,
  verificarEvento, verificarComando, conferirTelemetria,
  hashSenha, verificarSenha, LimiteErros, lerBasic, calcularCsp,
  criar,
};

'use strict';
// Testes do modulo lib/fechadura.js, com banco falso em memoria. Rodar: node --test test/   (na pasta servidor/nodered)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const F = require('../lib/fechadura.js');

const vetores = JSON.parse(fs.readFileSync(path.join(__dirname, 'vetores.json'), 'utf8'));
const CHAVE_HEX = vetores.chave;
const CHAVE = Buffer.from(CHAVE_HEX, 'hex');
const AGORA = 1764500000;
const PAINEL = fs.readFileSync(path.join(__dirname, '..', 'painel', 'index.html'), 'utf8');

// ---------------------------------------------------------------------------------------------------------------------
// Banco falso: responde cada consulta do modulo (identificada pelo proprio texto SQL) sobre listas em memoria.
// ---------------------------------------------------------------------------------------------------------------------
class BancoFalso {
  constructor(relogio) {
    this.relogio = relogio;
    this.portas = new Map();
    this.usuarios = new Map();
    this.eventos = [];
    this.estado = new Map();
    this.telemetria = [];
    this.comandos = [];
    this.rejeitadas = [];
    this.proxComando = 1;
    this.consultas = [];
    this.falhar = false;
  }

  addPorta(id) {
    this.portas.set(id, { id, descricao: `Porta ${id}`, ultimo_seq_evento: 0 });
  }

  async addUsuario(nome, papel, senha) {
    this.usuarios.set(nome, { nome, papel, senha_hash: await F.hashSenha(senha) });
  }

  async query(texto, p) {
    this.consultas.push({ texto, p });
    for (const x of p) assert.notEqual(x, undefined, 'parametro undefined');
    assert.ok(/\$1/.test(texto) || !p.length, 'consulta com parametros sem placeholders');
    if (this.falhar) throw new Error('banco indisponivel');
    const agora = this.relogio();
    const S = F.SQL;
    switch (texto) {
      case S.seqPorta: {
        const x = this.portas.get(p[0]);
        return { rows: x ? [{ ultimo_seq_evento: String(x.ultimo_seq_evento) }] : [], rowCount: x ? 1 : 0 };
      }
      case S.gravarEvento: {
        const x = this.portas.get(p[0]);
        if (!x || !(x.ultimo_seq_evento < p[1])) return { rows: [], rowCount: 0 };
        x.ultimo_seq_evento = p[1];
        const l = {
          id: this.eventos.length + 1, porta_id: p[0], seq: p[1], origem: p[2], resultado: p[3], n_batidas: p[4],
          margem: p[5], na_fila: p[6], horario_dispositivo: p[7], horario_envio: p[8], recebido_em: agora,
        };
        this.eventos.push(l);
        return { rows: [{ id: l.id }], rowCount: 1 };
      }
      case S.sinal: {
        if (!this.portas.has(p[0])) return { rows: [], rowCount: 0 };
        const e = this.estado.get(p[0]) || { estado: 'offline', atualizado_em: agora };
        e.ultimo_sinal = agora;
        this.estado.set(p[0], e);
        return { rows: [], rowCount: 1 };
      }
      case S.estado: {
        if (!this.portas.has(p[0])) return { rows: [], rowCount: 0 };
        const antes = this.estado.get(p[0]);
        const e = { estado: p[1], atualizado_em: agora, ultimo_sinal: p[1] === 'offline' ? (antes ? antes.ultimo_sinal : null) : agora };
        this.estado.set(p[0], e);
        return { rows: [], rowCount: 1 };
      }
      case S.telemetria: {
        if (!this.portas.has(p[0])) return { rows: [], rowCount: 0 };
        this.telemetria.push({ porta_id: p[0], t: p[1], up: p[2], pico: p[3], fundo: p[4], rssi: p[5], heap: p[6], fila: p[7], perdidas: p[8] });
        return { rows: [{ id: this.telemetria.length }], rowCount: 1 };
      }
      case S.criarComando: {
        if (!this.portas.has(p[0])) return { rows: [], rowCount: 0 };
        const l = { id: this.proxComando++, porta_id: p[0], usuario: p[1], tipo: p[2], situacao: 'enviado', criado_em: agora };
        this.comandos.push(l);
        return { rows: [{ id: String(l.id) }], rowCount: 1 };
      }
      case S.resolverComando: {
        const c = this.comandos.find((x) => x.porta_id === p[0] && x.situacao === 'enviado' && x.criado_em > agora - 90);
        if (!c) return { rows: [], rowCount: 0 };
        c.situacao = p[1];
        return { rows: [], rowCount: 1 };
      }
      case S.expirarComandos: {
        let n = 0;
        for (const c of this.comandos) {
          if (c.situacao === 'enviado' && c.criado_em <= agora - 90) { c.situacao = 'expirado'; n++; }
        }
        return { rows: [], rowCount: n };
      }
      case S.limparTelemetria:
        return { rows: [{ apagadas: '3' }], rowCount: 1 };
      case S.rejeitar:
        this.rejeitadas.push({ porta_id: p[0], topico: p[1], motivo: p[2], tamanho: p[3] });
        return { rows: [], rowCount: 1 };
      case S.usuario: {
        const u = this.usuarios.get(p[0]);
        return { rows: u ? [u] : [], rowCount: u ? 1 : 0 };
      }
      case S.portas:
        return { rows: [...this.portas.values()].map((x) => ({ id: x.id, descricao: x.descricao, ...(this.estado.get(x.id) || {}) })), rowCount: this.portas.size };
      case S.eventos: {
        let r = this.eventos.filter((e) => p[0] === null || e.porta_id === p[0]);
        r = r.sort((a, b) => b.horario_dispositivo - a.horario_dispositivo).slice(0, p[1]);
        return { rows: r.map((e) => ({ porta: e.porta_id, seq: e.seq, origem: e.origem, resultado: e.resultado, n_batidas: e.n_batidas, margem: e.margem, na_fila: e.na_fila })), rowCount: r.length };
      }
      case S.resumo: {
        const grupos = new Map();
        for (const e of this.eventos) {
          if (e.origem === 'painel' || (p[0] !== null && e.porta_id !== p[0])) continue;
          const dia = new Date(e.horario_dispositivo * 1000).toISOString().slice(0, 10);
          const k = `${dia}|${e.resultado}`;
          const g = grupos.get(k) || { dia, resultado: e.resultado, quantidade: 0, soma_margem: 0, n_margem: 0 };
          g.quantidade++;
          if (e.margem !== null) { g.soma_margem += e.margem; g.n_margem++; }
          grupos.set(k, g);
        }
        return { rows: [...grupos.values()], rowCount: grupos.size };
      }
      default:
        throw new Error(`consulta desconhecida: ${texto.slice(0, 60)}`);
    }
  }
}

function montar(opcoes = {}) {
  const estado = { agora: AGORA };
  const relogio = () => estado.agora;
  const db = new BancoFalso(relogio);
  db.addPorta('porta1');
  db.addPorta('porta2');
  const chaves = { porta1: CHAVE_HEX, porta2: 'ab'.repeat(32) };
  const s = F.criar({ db, chaves, relogio, painelHtml: PAINEL, ...opcoes });
  return { db, s, estado };
}

function evento(campos = {}, chave = CHAVE) {
  const c = { v: 1, d: 'porta1', s: 1, e: AGORA, t: AGORA - 5, o: 'batida', r: 'aceito', n: 6, m: 0.043, q: 0, ...campos };
  return F.assinar(chave, Buffer.from(JSON.stringify(c)));
}

const basic = (u, s) => 'Basic ' + Buffer.from(`${u}:${s}`).toString('base64');

// ---------------------------------------------------------------------------------------------------------------------
// Assinatura e referencia em Python
// ---------------------------------------------------------------------------------------------------------------------
test('HMAC igual ao calculado pelo Python', () => {
  assert.equal(F.calcularMac(CHAVE, vetores.mac_exemplo.corpo), vetores.mac_exemplo.mac);
  const m = F.assinar(CHAVE, Buffer.from(vetores.mac_exemplo.corpo));
  assert.equal(m.toString(), `${vetores.mac_exemplo.corpo}|${vetores.mac_exemplo.mac}`);
});

test('assinar recusa mensagem maior que 512 bytes', () => {
  assert.throws(() => F.assinar(CHAVE, Buffer.alloc(460, 0x20)), /512/);
  assert.doesNotThrow(() => F.assinar(CHAVE, Buffer.alloc(447, 0x20)));
});

test('chaveDeHex exige 64 caracteres hexadecimais', () => {
  assert.equal(F.chaveDeHex(CHAVE_HEX).length, 32);
  assert.throws(() => F.chaveDeHex('abc'));
  assert.throws(() => F.chaveDeHex('zz'.repeat(32)));
});

test(`veredito igual ao da referencia Python em todos os ${vetores.casos.length} vetores`, async (t) => {
  for (const c of vetores.casos) {
    await t.test(c.nome, () => {
      const msg = Buffer.from(c.msg, 'base64');
      const chave = c.chave ? Buffer.from(c.chave, 'hex') : null;
      const v = c.tipo === 'evento'
        ? F.verificarEvento(msg, chave, c.id, c.agora, c.ultimo)
        : F.verificarComando(msg, chave, c.id, c.agora, c.ultimo);
      assert.equal(v.motivo, c.motivo, `motivo (${v.detalhe})`);
      assert.equal(v.ok, c.ok);
    });
  }
});

test('os vetores cobrem os cinco motivos de rejeicao e o caso valido', () => {
  const motivos = new Set(vetores.casos.map((c) => c.motivo));
  for (const m of ['ok', 'formato', 'mac', 'json', 'janela', 'repeticao']) assert.ok(motivos.has(m), m);
});

test('hash de senha: formato, round trip e hash gerado pelo Python', async () => {
  const h = await F.hashSenha('segredo');
  assert.match(h, /^scrypt\$16384\$8\$1\$[A-Za-z0-9+/]{22}==\$[A-Za-z0-9+/]{43}=$/);
  assert.equal(await F.verificarSenha('segredo', h), true);
  assert.equal(await F.verificarSenha('segredo ', h), false);
  assert.equal(await F.verificarSenha('', h), false);
  assert.notEqual(await F.hashSenha('segredo'), h, 'sal aleatorio');
  assert.equal(await F.verificarSenha(vetores.scrypt.senha, vetores.scrypt.hash), true);
  assert.equal(await F.verificarSenha('outra', vetores.scrypt.hash), false);
});

test('verificarSenha recusa hash malformado e parametros abusivos', async () => {
  for (const ruim of ['', 'abc', 'scrypt$1$2', 'bcrypt$16384$8$1$AAAA$BBBB', 'scrypt$16384$8$1$AA==$AA==',
    'scrypt$999999999$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=',
    'scrypt$16383$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=']) {
    assert.equal(await F.verificarSenha('x', ruim), false, ruim);
  }
  assert.equal(await F.verificarSenha('x'.repeat(300), vetores.scrypt.hash), false);
});

// ---------------------------------------------------------------------------------------------------------------------
// Eventos
// ---------------------------------------------------------------------------------------------------------------------
test('evento valido: grava, atualiza o numero de sequencia e o ultimo sinal', async () => {
  const { db, s } = montar();
  const r = await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: 7, m: 0.043, q: 1 }));
  assert.equal(r.ok, true);
  assert.equal(db.eventos.length, 1);
  const e = db.eventos[0];
  assert.deepEqual([e.porta_id, e.seq, e.origem, e.resultado, e.n_batidas, e.margem, e.na_fila],
    ['porta1', 7, 'batida', 'aceito', 6, 0.043, true]);
  assert.equal(e.horario_dispositivo, AGORA - 5);
  assert.equal(e.horario_envio, AGORA);
  assert.equal(db.portas.get('porta1').ultimo_seq_evento, 7);
  assert.equal(db.estado.get('porta1').ultimo_sinal, AGORA);
  assert.equal(db.rejeitadas.length, 0);
});

test('evento com m null grava margem nula', async () => {
  const { db, s } = montar();
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ m: null, r: 'rejeitado' }));
  assert.equal(db.eventos[0].margem, null);
});

test('rejeicoes: cada motivo e gravado em mensagem_rejeitada e nada entra em evento_acesso', async () => {
  const casos = [
    ['formato', Buffer.from('sem barra'), 'casa/porta/porta1/evento'],
    ['mac', evento({}, Buffer.alloc(32, 1)), 'casa/porta/porta1/evento'],
    ['json', F.assinar(CHAVE, Buffer.from('{"v":1}')), 'casa/porta/porta1/evento'],
    ['janela', evento({ e: AGORA - 31 }), 'casa/porta/porta1/evento'],
    ['mac', evento({}), 'casa/porta/porta9/evento'], // porta sem chave
    ['mac', evento({}), 'casa/porta/porta2/evento'], // chave de outra porta
  ];
  for (const [motivo, msg, topico] of casos) {
    const { db, s } = montar();
    const r = await s.tratarMensagem(topico, msg);
    assert.equal(r.ok, false);
    assert.equal(r.motivo, motivo, topico);
    assert.equal(db.eventos.length, 0);
    assert.equal(db.rejeitadas.length, 1);
    assert.equal(db.rejeitadas[0].motivo, motivo);
    assert.equal(db.rejeitadas[0].topico, topico);
    assert.equal(db.rejeitadas[0].tamanho, msg.length);
    assert.equal(db.estado.size, 0, 'mensagem rejeitada nao atualiza o sinal');
  }
});

test('repeticao: reenvio da mesma mensagem e sequencia menor sao rejeitados', async () => {
  const { db, s } = montar();
  const topico = 'casa/porta/porta1/evento';
  assert.equal((await s.tratarMensagem(topico, evento({ s: 10 }))).ok, true);
  const dup = await s.tratarMensagem(topico, evento({ s: 10 }));
  assert.equal(dup.motivo, 'repeticao');
  assert.equal((await s.tratarMensagem(topico, evento({ s: 9 }))).motivo, 'repeticao');
  assert.equal((await s.tratarMensagem(topico, evento({ s: 11 }))).ok, true);
  assert.equal(db.eventos.length, 2);
  assert.deepEqual(db.rejeitadas.map((x) => x.motivo), ['repeticao', 'repeticao']);
  assert.equal(db.portas.get('porta1').ultimo_seq_evento, 11);
});

test('repeticao entre portas e independente', async () => {
  const { s } = montar();
  assert.equal((await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: 5 }))).ok, true);
  const r = await s.tratarMensagem('casa/porta/porta2/evento', evento({ d: 'porta2', s: 5 }, Buffer.alloc(32, 0xab)));
  assert.equal(r.ok, true);
});

test('janela de 30 s: aceita nos limites e rejeita depois', async () => {
  const { s, estado } = montar();
  const topico = 'casa/porta/porta1/evento';
  estado.agora = AGORA + 30;
  assert.equal((await s.tratarMensagem(topico, evento({ s: 1 }))).ok, true);
  estado.agora = AGORA + 31;
  assert.equal((await s.tratarMensagem(topico, evento({ s: 2 }))).motivo, 'janela');
  estado.agora = AGORA - 30;
  assert.equal((await s.tratarMensagem(topico, evento({ s: 3 }))).ok, true);
  estado.agora = AGORA - 31;
  assert.equal((await s.tratarMensagem(topico, evento({ s: 4 }))).motivo, 'janela');
});

test('porta com chave mas sem linha no banco: rejeitada como porta_desconhecida', async () => {
  const { db, s } = montar();
  db.portas.delete('porta1');
  const r = await s.tratarMensagem('casa/porta/porta1/evento', evento());
  assert.equal(r.motivo, 'porta_desconhecida');
});

test('t absurdo e rejeitado antes do banco', async () => {
  const { db, s } = montar();
  const r = await s.tratarMensagem('casa/porta/porta1/evento', evento({ t: 99999999999999 }));
  assert.equal(r.motivo, 'json');
  assert.equal(db.eventos.length, 0);
});

test('evento de comando do painel resolve o comando pendente', async () => {
  const { db, s, estado } = montar();
  const c = await s.criarComando('porta1', 'abrir', 'familiar');
  assert.equal(db.comandos[0].situacao, 'enviado');
  estado.agora += 3;
  const r = await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: 1, e: estado.agora, o: 'painel', r: 'aceito', n: 0, m: null }));
  assert.equal(r.ok, true);
  assert.equal(db.comandos[0].situacao, 'confirmado');
  assert.equal(c.seq, db.comandos[0].id);
});

test('comando rejeitado pela porta e cadastro concluido', async () => {
  const { db, s, estado } = montar();
  await s.criarComando('porta1', 'abrir', 'morador');
  await s.criarComando('porta1', 'cadastrar', 'morador');
  const base = { o: 'painel', n: 0, m: null, e: estado.agora };
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ ...base, s: 1, r: 'rejeitado' }));
  assert.equal(db.comandos[0].situacao, 'rejeitado');
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ ...base, s: 2, r: 'cadastro', n: 6 }));
  assert.equal(db.comandos[1].situacao, 'confirmado');
});

test('evento de batida nao mexe nos comandos', async () => {
  const { db, s } = montar();
  await s.criarComando('porta1', 'abrir', 'morador');
  await s.tratarMensagem('casa/porta/porta1/evento', evento());
  assert.equal(db.comandos[0].situacao, 'enviado');
});

test('comando sem resposta em 90 s vira expirado; evento tardio nao o resolve', async () => {
  const { db, s, estado } = montar();
  await s.criarComando('porta1', 'abrir', 'morador');
  estado.agora += 89;
  assert.equal(await s.expirarComandos(), 0);
  estado.agora += 1;
  assert.equal(await s.expirarComandos(), 1);
  assert.equal(db.comandos[0].situacao, 'expirado');
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ o: 'painel', n: 0, m: null, e: estado.agora, t: estado.agora }));
  assert.equal(db.comandos[0].situacao, 'expirado');
});

test('banco indisponivel: o erro chega a quem chamou (o no registra)', async () => {
  const { db, s } = montar();
  db.falhar = true;
  await assert.rejects(s.tratarMensagem('casa/porta/porta1/evento', evento()), /banco indisponivel/);
});

test('topico fora do formato e comando nao vao ao banco', async () => {
  const { db, s } = montar();
  assert.equal((await s.tratarMensagem('outra/coisa', Buffer.from('x'))).motivo, 'topico');
  assert.equal((await s.tratarMensagem('casa/porta/porta1/comando', Buffer.from('x'))).motivo, 'ignorado');
  assert.equal(db.consultas.length, 0);
});

test('toda consulta ao banco e parametrizada: nenhum dado externo entra no texto SQL', async () => {
  const { db, s } = montar();
  const veneno = "porta1'; DROP TABLE evento_acesso;--";
  await s.tratarMensagem(`casa/porta/${veneno}/evento`, evento());
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ o: veneno }));
  await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from(veneno));
  for (const q of db.consultas) assert.ok(!q.texto.includes('DROP'), q.texto);
  assert.ok(db.rejeitadas.every((r) => r.porta_id.length <= 64 && r.topico.length <= 200));
  for (const q of db.consultas) {
    const n = (q.texto.match(/\$\d+/g) || []).length;
    assert.ok(n >= q.p.length || q.p.length === 0, q.texto);
  }
});

// ---------------------------------------------------------------------------------------------------------------------
// Estado e telemetria
// ---------------------------------------------------------------------------------------------------------------------
test('estado valido atualiza estado_porta no lugar', async () => {
  const { db, s, estado } = montar();
  for (const e of ['trancada', 'aberta', 'bloqueada']) {
    assert.equal((await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from(e))).ok, true);
    assert.equal(db.estado.get('porta1').estado, e);
  }
  assert.equal(db.estado.size, 1);
  assert.equal(db.estado.get('porta1').ultimo_sinal, estado.agora);
});

test('estado offline (Last Will) nao conta como sinal', async () => {
  const { db, s, estado } = montar();
  await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('offline'));
  assert.equal(db.estado.get('porta1').ultimo_sinal, null);
  await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('trancada'));
  estado.agora += 100;
  await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('offline'));
  assert.equal(db.estado.get('porta1').ultimo_sinal, AGORA);
});

test('estado invalido ou de porta desconhecida e rejeitado', async () => {
  const { db, s } = montar();
  assert.equal((await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('"aberta"'))).motivo, 'estado');
  assert.equal((await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('ABERTA'))).motivo, 'estado');
  assert.equal((await s.tratarMensagem('casa/porta/porta9/estado', Buffer.from('aberta'))).motivo, 'porta_desconhecida');
  assert.equal(db.estado.size, 0);
  assert.equal(db.rejeitadas.length, 3);
});

const TELE = { v: 1, d: 'porta1', t: AGORA, up: 3600, pico: 1234, fundo: 12.5, rssi: -61, heap: 182340, fila: 0, perdidas: 0 };

test('telemetria valida e gravada e atualiza o ultimo sinal', async () => {
  const { db, s } = montar();
  const r = await s.tratarMensagem('casa/porta/porta1/telemetria', Buffer.from(JSON.stringify(TELE)));
  assert.equal(r.ok, true);
  assert.deepEqual(db.telemetria[0], { porta_id: 'porta1', t: AGORA, up: 3600, pico: 1234, fundo: 12.5, rssi: -61, heap: 182340, fila: 0, perdidas: 0 });
  assert.equal(db.estado.get('porta1').ultimo_sinal, AGORA);
});

test('telemetria invalida: campo faltando, tipo errado, d diferente, JSON ruim, t absurdo', async () => {
  const ruins = [
    { ...TELE, up: undefined }, { ...TELE, pico: 'x' }, { ...TELE, d: 'porta2' }, { ...TELE, fundo: null },
    { ...TELE, rssi: 1.5 }, { ...TELE, extra: 1 }, { ...TELE, v: 2 }, { ...TELE, t: 1e15 },
  ];
  for (const t of ruins) {
    const { db, s } = montar();
    const r = await s.tratarMensagem('casa/porta/porta1/telemetria', Buffer.from(JSON.stringify(t)));
    assert.equal(r.motivo, 'json', JSON.stringify(t));
    assert.equal(db.telemetria.length, 0);
  }
  const { s } = montar();
  assert.equal((await s.tratarMensagem('casa/porta/porta1/telemetria', Buffer.from('nao e json'))).motivo, 'json');
});

test('limparTelemetria devolve o numero de linhas apagadas', async () => {
  const { s } = montar();
  assert.equal(await s.limparTelemetria(), 3);
});

// ---------------------------------------------------------------------------------------------------------------------
// Comandos (aplicacao -> porta)
// ---------------------------------------------------------------------------------------------------------------------
test('comando criado e assinado, e a porta o aceita pelas regras da Secao 4.2', async () => {
  const { db, s, estado } = montar();
  const c = await s.criarComando('porta1', 'abrir', 'familiar');
  assert.equal(c.topico, 'casa/porta/porta1/comando');
  assert.equal(c.qos, 1);
  assert.equal(c.retain, false);
  assert.equal(c.seq, 1);
  assert.deepEqual([db.comandos[0].usuario, db.comandos[0].tipo, db.comandos[0].situacao], ['familiar', 'abrir', 'enviado']);
  assert.ok(c.payload.length <= 512);
  const corpo = JSON.parse(c.payload.subarray(0, c.payload.lastIndexOf(0x7c)).toString());
  assert.deepEqual(corpo, { v: 1, d: 'porta1', s: 1, e: estado.agora, c: 'abrir', u: 'familiar' });
  assert.equal(F.verificarComando(c.payload, CHAVE, 'porta1', estado.agora, 0).ok, true);
  assert.equal(F.verificarComando(c.payload, CHAVE, 'porta1', estado.agora, 1).motivo, 'repeticao');
  assert.equal(F.verificarComando(c.payload, CHAVE, 'porta1', estado.agora + 31, 0).motivo, 'janela');
  assert.equal(F.verificarComando(c.payload, CHAVE, 'porta2', estado.agora, 0).motivo, 'json');
  assert.equal(F.verificarComando(c.payload, Buffer.alloc(32, 9), 'porta1', estado.agora, 0).motivo, 'mac');
  const c2 = await s.criarComando('porta1', 'cadastrar', 'morador');
  assert.equal(c2.seq, 2, 'a sequencia cresce');
  assert.equal(JSON.parse(c2.payload.subarray(0, c2.payload.lastIndexOf(0x7c)).toString()).c, 'cadastrar');
});

test('criarComando: porta desconhecida devolve null e argumentos invalidos lancam erro', async () => {
  const { s } = montar();
  assert.equal(await s.criarComando('porta7', 'abrir', 'morador'), null);
  await assert.rejects(s.criarComando('PORTA1', 'abrir', 'morador'));
  await assert.rejects(s.criarComando('porta1', 'apagar', 'morador'));
  await assert.rejects(s.criarComando('porta1', 'abrir', 'Morador!'));
});

test('montarCorpoComando segue o exemplo do contrato', () => {
  const b = F.montarCorpoComando({ d: 'porta1', s: 57, e: 1764500000, c: 'abrir', u: 'familiar' });
  assert.equal(b.toString(), '{"v":1,"d":"porta1","s":57,"e":1764500000,"c":"abrir","u":"familiar"}');
});

// ---------------------------------------------------------------------------------------------------------------------
// Autenticacao e API
// ---------------------------------------------------------------------------------------------------------------------
async function montarComUsuarios(opcoes) {
  const m = montar(opcoes);
  await m.db.addUsuario('morador', 'morador', 'senha-do-morador');
  await m.db.addUsuario('familiar', 'familiar', 'senha-do-familiar');
  return m;
}

const GET = (caminho, extra = {}) => ({ metodo: 'GET', caminho, query: {}, headers: { authorization: basic('morador', 'senha-do-morador') }, ip: '10.0.0.1', ...extra });

test('sem credencial: 401 com WWW-Authenticate Basic, em todas as rotas', async () => {
  const { s } = await montarComUsuarios();
  for (const c of ['/painel', '/api/portas', '/api/eventos', '/api/resumo', '/api/comando', '/nao-existe']) {
    const r = await s.api({ metodo: c === '/api/comando' ? 'POST' : 'GET', caminho: c, query: {}, headers: {}, ip: '1.1.1.1' });
    assert.equal(r.status, 401, c);
    assert.match(r.headers['WWW-Authenticate'], /^Basic /);
    assert.equal(r.publicar, undefined);
  }
});

test('credencial errada: 401; usuario inexistente e senha errada sao indistinguiveis', async () => {
  const { s } = await montarComUsuarios();
  const a = await s.api(GET('/api/portas', { headers: { authorization: basic('morador', 'errada') } }));
  const b = await s.api(GET('/api/portas', { headers: { authorization: basic('ninguem', 'errada') } }));
  assert.equal(a.status, 401);
  assert.equal(a.body, b.body);
  for (const h of ['Basic', 'Basic !!!', 'Bearer abc', basic('so-usuario', '').replace(/:.*/, ''), 'Basic ' + Buffer.from('semdoispontos').toString('base64')]) {
    assert.equal((await s.api(GET('/api/portas', { headers: { authorization: h } }))).status, 401, h);
  }
});

test('usuario com caracteres fora do formato nem chega ao banco', async () => {
  const { db, s } = await montarComUsuarios();
  const r = await s.api(GET('/api/portas', { headers: { authorization: basic("x'; DROP TABLE usuario;--", 'a') } }));
  assert.equal(r.status, 401);
  assert.equal(db.consultas.filter((q) => q.texto === F.SQL.usuario).length, 0);
});

test('credencial correta de cada usuario: 200', async () => {
  const { s } = await montarComUsuarios();
  assert.equal((await s.api(GET('/api/portas'))).status, 200);
  assert.equal((await s.api(GET('/api/portas', { headers: { authorization: basic('familiar', 'senha-do-familiar') } }))).status, 200);
  const r = await s.autenticar(basic('familiar', 'senha-do-familiar'), '2.2.2.2');
  assert.deepEqual(r, { ok: true, usuario: 'familiar', papel: 'familiar' });
});

test('limite: 5 erros seguidos bloqueiam por 60 s, mesmo com a senha certa; depois libera', async () => {
  const { s, estado } = await montarComUsuarios();
  const ruim = { headers: { authorization: basic('morador', 'errada') } };
  for (let i = 0; i < 5; i++) assert.equal((await s.api(GET('/api/portas', ruim))).status, 401, `erro ${i + 1}`);
  const bloqueado = await s.api(GET('/api/portas'));
  assert.equal(bloqueado.status, 429);
  assert.equal(bloqueado.headers['Retry-After'], '60');
  estado.agora += 59;
  assert.equal((await s.api(GET('/api/portas'))).status, 429);
  estado.agora += 1;
  assert.equal((await s.api(GET('/api/portas'))).status, 200);
});

test('limite por usuario vale para enderecos diferentes; por endereco vale para usuarios diferentes', async () => {
  const { s } = await montarComUsuarios();
  for (let i = 0; i < 5; i++) await s.api(GET('/api/portas', { ip: `9.9.9.${i}`, headers: { authorization: basic('morador', 'x') } }));
  assert.equal((await s.api(GET('/api/portas', { ip: '8.8.8.8' }))).status, 429, 'usuario bloqueado de outro endereco');
  assert.equal((await s.api(GET('/api/portas', { ip: '8.8.8.8', headers: { authorization: basic('familiar', 'senha-do-familiar') } }))).status, 200);
  for (let i = 0; i < 5; i++) await s.api(GET('/api/portas', { ip: '7.7.7.7', headers: { authorization: basic(`u${i}`, 'x') } }));
  assert.equal((await s.api(GET('/api/portas', { ip: '7.7.7.7', headers: { authorization: basic('familiar', 'senha-do-familiar') } }))).status, 429);
});

test('acerto zera a contagem de erros; falta de credencial nao conta como erro', async () => {
  const { s } = await montarComUsuarios();
  const ruim = { headers: { authorization: basic('morador', 'x') } };
  for (let i = 0; i < 4; i++) await s.api(GET('/api/portas', ruim));
  assert.equal((await s.api(GET('/api/portas'))).status, 200);
  for (let i = 0; i < 4; i++) await s.api(GET('/api/portas', ruim));
  assert.equal((await s.api(GET('/api/portas'))).status, 200, 'so 4 erros desde o ultimo acerto');
  for (let i = 0; i < 20; i++) assert.equal((await s.api(GET('/api/portas', { headers: {} }))).status, 401);
  assert.equal((await s.api(GET('/api/portas'))).status, 200);
});

test('GET /painel devolve o HTML com CSP e sem cache', async () => {
  const { s } = await montarComUsuarios();
  const r = await s.api(GET('/painel'));
  assert.equal(r.status, 200);
  assert.match(r.headers['Content-Type'], /^text\/html/);
  assert.equal(r.body, PAINEL);
  assert.match(r.headers['Content-Security-Policy'], /default-src 'none'/);
  assert.match(r.headers['Content-Security-Policy'], /script-src 'sha256-[A-Za-z0-9+/]{43}='/);
  assert.equal(r.headers['Cache-Control'], 'no-store');
});

test('o hash do CSP bate com o script e o estilo do painel', () => {
  const crypto = require('node:crypto');
  const script = /<script[^>]*>([\s\S]*?)<\/script>/i.exec(PAINEL)[1];
  const estilo = /<style[^>]*>([\s\S]*?)<\/style>/i.exec(PAINEL)[1];
  const csp = F.calcularCsp(PAINEL);
  assert.ok(csp.includes(`'sha256-${crypto.createHash('sha256').update(script).digest('base64')}'`));
  assert.ok(csp.includes(`'sha256-${crypto.createHash('sha256').update(estilo).digest('base64')}'`));
  assert.ok(!/<script[^>]+src=/i.test(PAINEL), 'o painel nao carrega script externo');
  assert.ok(!/https?:\/\//i.test(PAINEL.replace(/<!--[\s\S]*?-->/g, '')), 'o painel nao referencia endereco externo');
});

test('GET /api/portas lista as portas com estado, atualizado_em e ultimo_sinal', async () => {
  const { s } = await montarComUsuarios();
  await s.tratarMensagem('casa/porta/porta1/estado', Buffer.from('aberta'));
  const r = await s.api(GET('/api/portas'));
  const lista = JSON.parse(r.body);
  assert.equal(lista.length, 2);
  assert.deepEqual(lista[0], { id: 'porta1', descricao: 'Porta porta1', estado: 'aberta', atualizado_em: AGORA, ultimo_sinal: AGORA });
  assert.deepEqual(lista[1], { id: 'porta2', descricao: 'Porta porta2', estado: 'offline', atualizado_em: null, ultimo_sinal: null });
  assert.match(r.headers['Content-Type'], /^application\/json/);
});

test('GET /api/eventos: padrao 50, filtro por porta, maximo 500, validacao', async () => {
  const { db, s } = await montarComUsuarios();
  for (let i = 1; i <= 60; i++) await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: i, t: AGORA - 100 + i }));
  await s.tratarMensagem('casa/porta/porta2/evento', evento({ d: 'porta2', s: 1 }, Buffer.alloc(32, 0xab)));
  const todos = JSON.parse((await s.api(GET('/api/eventos'))).body);
  assert.equal(todos.length, 50);
  const p1 = JSON.parse((await s.api(GET('/api/eventos', { query: { porta: 'porta1', limite: '5' } }))).body);
  assert.equal(p1.length, 5);
  assert.deepEqual(p1.map((e) => e.seq), [60, 59, 58, 57, 56]);
  assert.ok(p1.every((e) => e.porta === 'porta1'));
  await s.api(GET('/api/eventos', { query: { limite: '9999' } }));
  const ultima = db.consultas.filter((q) => q.texto === F.SQL.eventos).pop();
  assert.equal(ultima.p[1], 500);
  for (const q of [{ porta: 'PORTA1' }, { porta: "x'y" }, { limite: '0' }, { limite: 'abc' }, { limite: '-1' }, { limite: '1.5' }]) {
    assert.equal((await s.api(GET('/api/eventos', { query: q }))).status, 400, JSON.stringify(q));
  }
});

test('GET /api/resumo: por dia, com tentativas por resultado e margem media', async () => {
  const { s } = await montarComUsuarios();
  let n = 0;
  for (const [r, m] of [['aceito', 0.04], ['aceito', 0.06], ['rejeitado', -0.02], ['bloqueado', null]]) {
    await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: ++n, r, m }));
  }
  await s.tratarMensagem('casa/porta/porta1/evento', evento({ s: ++n, o: 'painel', n: 0, m: null }));
  const lista = JSON.parse((await s.api(GET('/api/resumo', { query: { porta: 'porta1', dias: '7' } }))).body);
  assert.equal(lista.length, 1);
  assert.deepEqual(lista[0], { dia: '2025-11-30', aceito: 2, rejeitado: 1, bloqueado: 1, cadastro: 0, total: 4, margem_media: 0.027 });
  for (const q of [{ dias: '0' }, { dias: 'x' }, { porta: 'a b' }]) {
    assert.equal((await s.api(GET('/api/resumo', { query: q }))).status, 400);
  }
});

test('rotas desconhecidas e metodos errados', async () => {
  const { s } = await montarComUsuarios();
  assert.equal((await s.api(GET('/nao-existe'))).status, 404);
  assert.equal((await s.api(GET('/api/comando'))).status, 405);
  const r = await s.api({ ...GET('/api/portas'), metodo: 'POST' });
  assert.equal(r.status, 405);
  assert.equal(r.headers.Allow, 'GET');
});

const POST = (corpo, extra = {}) => ({
  metodo: 'POST', caminho: '/api/comando', query: {}, corpo,
  headers: { authorization: basic('familiar', 'senha-do-familiar'), 'x-requested-with': 'fechadura' }, ip: '10.0.0.2', ...extra,
});

test('POST /api/comando: cria o comando, responde {ok, seq} e pede a publicacao assinada', async () => {
  const { db, s, estado } = await montarComUsuarios();
  const r = await s.api(POST({ porta: 'porta1', tipo: 'abrir' }));
  assert.equal(r.status, 200);
  assert.deepEqual(JSON.parse(r.body), { ok: true, seq: 1 });
  assert.equal(r.publicar.topic, 'casa/porta/porta1/comando');
  assert.equal(r.publicar.qos, 1);
  assert.equal(r.publicar.retain, false);
  assert.equal(F.verificarComando(r.publicar.payload, CHAVE, 'porta1', estado.agora, 0).ok, true);
  assert.equal(JSON.parse(r.publicar.payload.subarray(0, r.publicar.payload.lastIndexOf(0x7c)).toString()).u, 'familiar');
  assert.equal(db.comandos[0].usuario, 'familiar');
  const r2 = await s.api(POST('{"porta":"porta2","tipo":"cadastrar"}'));
  assert.deepEqual(JSON.parse(r2.body), { ok: true, seq: 2 }, 'corpo em texto tambem e aceito');
  assert.equal(r2.publicar.topic, 'casa/porta/porta2/comando');
});

test('POST /api/comando: exige X-Requested-With, corpo valido e porta conhecida', async () => {
  const { db, s } = await montarComUsuarios();
  const semCab = POST({ porta: 'porta1', tipo: 'abrir' });
  delete semCab.headers['x-requested-with'];
  assert.equal((await s.api(semCab)).status, 403);
  const cabErrado = POST({ porta: 'porta1', tipo: 'abrir' });
  cabErrado.headers['x-requested-with'] = 'XMLHttpRequest';
  assert.equal((await s.api(cabErrado)).status, 403);
  for (const corpo of [undefined, null, 'nao json', [], 7, {}, { porta: 'porta1' }, { tipo: 'abrir' }, { porta: 'porta1', tipo: 'apagar' },
    { porta: 'PORTA1', tipo: 'abrir' }, { porta: 'porta1', tipo: 'abrir', extra: 1 }, { porta: 5, tipo: 'abrir' }]) {
    assert.equal((await s.api(POST(corpo))).status, 400, JSON.stringify(corpo));
  }
  const desconhecida = await s.api(POST({ porta: 'porta9', tipo: 'abrir' }));
  assert.equal(desconhecida.status, 404);
  assert.equal(desconhecida.publicar, undefined);
  assert.equal(db.comandos.length, 0, 'nada foi gravado');
});

test('POST /api/comando exige autenticacao e o cabecalho vale mesmo com senha certa', async () => {
  const { db, s } = await montarComUsuarios();
  const semAut = POST({ porta: 'porta1', tipo: 'abrir' });
  delete semAut.headers.authorization;
  const r = await s.api(semAut);
  assert.equal(r.status, 401);
  assert.equal(r.publicar, undefined);
  assert.equal(db.comandos.length, 0);
});

test('nomes de cabecalho em maiusculas e minusculas sao aceitos', async () => {
  const { s } = await montarComUsuarios();
  const r = await s.api({ metodo: 'POST', caminho: '/api/comando', query: {}, corpo: { porta: 'porta1', tipo: 'abrir' },
    headers: { Authorization: basic('morador', 'senha-do-morador'), 'X-Requested-With': 'fechadura' }, ip: '3.3.3.3' });
  assert.equal(r.status, 200);
});

test('LimiteErros isolado', () => {
  const l = new F.LimiteErros(3, 10);
  l.falha('a', 0); l.falha('a', 1);
  assert.equal(l.espera('a', 2), 0);
  l.falha('a', 2);
  assert.equal(l.espera('a', 2), 10);
  assert.equal(l.espera('a', 12), 0);
  assert.equal(l.espera('b', 2), 0);
  l.zerar('a');
  assert.equal(l.espera('a', 2), 0);
});

'use strict';
/*
 * Node-RED da fechadura (PROTOCOLO.md, Secao 8.3).
 * Editor desligado, so HTTPS, credenciais em texto no flows_cred.json (credentialSecret: false; o arquivo e gerado por
 * preparar.py, fica fora do git e so o dono do computador o le).
 * Os caminhos sao relativos a esta pasta: /data no contêiner e servidor/nodered no uso sem Docker.
 */
const fs = require('node:fs');
const path = require('node:path');
const { Pool } = require('pg');
const fechadura = require('./lib/fechadura.js');

const DADOS = __dirname;
const CERTS = process.env.CERTS_DIR || '/certs';
const FUSO = process.env.FUSO || process.env.TZ || 'America/Sao_Paulo';

const chaves = JSON.parse(fs.readFileSync(path.join(DADOS, 'segredos', 'chaves.json'), 'utf8'));
const painelHtml = fs.readFileSync(path.join(DADOS, 'painel', 'index.html'), 'utf8');

// O pg le PGHOST, PGPORT, PGDATABASE, PGUSER e PGPASSWORD do ambiente.
const pool = new Pool({ max: 5, idleTimeoutMillis: 30000, connectionTimeoutMillis: 5000 });
pool.on('error', (erro) => console.error('[pg] conexao ociosa com erro:', erro.message));

const servico = fechadura.criar({
  db: pool,
  chaves,
  painelHtml,
  fuso: FUSO,
  registrar: (texto) => console.warn('[fechadura]', texto),
});

module.exports = {
  flowFile: 'flows.json',
  credentialSecret: false,
  uiHost: '0.0.0.0',
  uiPort: Number(process.env.PORT) || 1880,

  // Sem editor e sem API de administracao: nada para atacar alem das cinco rotas dos fluxos.
  httpAdminRoot: false,
  httpNodeRoot: '/',
  disableEditor: true,

  https: {
    key: fs.readFileSync(path.join(CERTS, 'servidor.key')),
    cert: fs.readFileSync(path.join(CERTS, 'servidor.crt')),
    minVersion: 'TLSv1.2',
  },

  // O objeto "servico" (lib/fechadura.js) e o unico que os nos de funcao usam.
  functionGlobalContext: { servico },
  functionExternalModules: false,
  contextStorage: { default: { module: 'memory' } },

  telemetry: { enabled: false },
  logging: { console: { level: 'info', metrics: false, audit: false } },
};

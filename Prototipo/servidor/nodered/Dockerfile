# Node-RED 4 + modulo pg (PROTOCOLO.md, Secao 8.1). NAO foi construida nesta maquina (sem Docker).
# Os arquivos da aplicacao (settings.js, flows.json, lib/, painel/, segredos/) entram por volume, ver docker-compose.yml.
ARG NODERED_TAG=4.0.9-minimal
FROM nodered/node-red:${NODERED_TAG}

USER root
RUN mkdir -p /opt/fechadura && cd /opt/fechadura \
 && npm install --no-fund --no-audit --omit=dev pg@8 \
 && chown -R node-red:root /opt/fechadura
USER node-red

# O settings.js do /data faz require('pg'): o NODE_PATH aponta para a instalacao acima.
ENV NODE_PATH=/opt/fechadura/node_modules

"""Modelo de ritmo (o que a pessoa SABE) e de ataque de imitacao.

Cada pessoa tem um ritmo-alvo de (K-1) intervalos. Ao executar:
  - fator de andamento comum a todos os intervalos da repeticao (lognormal, sd_tempo), que a normalizacao remove;
  - ruido de execucao por intervalo (sd relativo sd_exec, proprio da pessoa).
Atacantes:
  zero_effort : bate o ritmo dele proprio (nao conhece o da vitima)
  informado   : ouviu o ritmo da vitima e tenta repeti-lo; erro de percepcao/execucao sd_att
Pontuacao = distancia L2 entre intervalos normalizados (soma = 1).
TODOS os parametros sao SUPOSICOES do simulador; o artigo deve varrer sd_att e mostrar a sensibilidade.
"""
import numpy as np


def norm(iv):
    return iv / iv.sum(axis=-1, keepdims=True)


def person_rhythms(n, K, rng):
    iv = rng.lognormal(np.log(0.35), 0.45, size=(n, K - 1))
    return iv, rng.uniform(0.04, 0.10, size=n)          # ritmo-alvo, sd_exec proprio


def execute(target, sd_exec, rng, sd_tempo=0.08, reps=1):
    """target (K-1,), devolve (reps, K-1) intervalos executados."""
    tempo = rng.lognormal(0, sd_tempo, size=(reps, 1))
    return target * tempo * (1 + rng.normal(0, sd_exec, size=(reps, len(target))))


def dist(a, b):
    return np.sqrt(((norm(a) - norm(b)) ** 2).sum(axis=-1))


def attempts(n_people, K, reps, sd_att, rng):
    """Devolve (genuinas, zero_effort, informado) como vetores de distancia."""
    tgt, sdx = person_rhythms(n_people, K, rng)
    gen, ze, inf = [], [], []
    for p in range(n_people):
        # modelo do dono: media de 3 execucoes de cadastro
        enroll = norm(execute(tgt[p], sdx[p], rng, reps=3)).mean(0)
        g = execute(tgt[p], sdx[p], rng, reps=reps)
        gen.append(dist(g, enroll[None]))
        q = rng.integers(0, n_people)
        while q == p:
            q = rng.integers(0, n_people)
        z = execute(tgt[q], sdx[q], rng, reps=reps)
        ze.append(dist(z, enroll[None]))
        a = tgt[p] * (1 + rng.normal(0, sd_att, size=(reps, K - 1)))       # ouviu o ritmo, erra
        a = execute(a[0], sdx[q], rng, reps=reps) if reps == 1 else np.stack([execute(a[i], sdx[q], rng)[0] for i in range(reps)])
        inf.append(dist(a, enroll[None]))
    return np.concatenate(gen), np.concatenate(ze), np.concatenate(inf)

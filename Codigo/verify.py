"""Verificacao biometrica por pessoa (uma classe) e metricas com incerteza.

Estrutura de dados padrao em todo o projeto:  X[p, s, k, d]
  p = pessoa, s = sessao, k = batida dentro da sessao, d = caracteristica.
Funciona igual para os dados reais (15 pessoas) e para os simulados (ate 10 mil).
"""
import numpy as np


def eer_from_scores(gen, imp):
    """gen, imp: pontuacoes de DISTANCIA (menor = mais parecido). Devolve (EER, limiar)."""
    gen, imp = np.asarray(gen), np.asarray(imp)
    allv = np.sort(np.unique(np.concatenate([gen, imp])))
    if len(allv) > 600:
        allv = np.quantile(allv, np.linspace(0, 1, 600))
    best, thr = 1.0, allv[0]
    for t in allv:
        frr = np.mean(gen > t)
        far = np.mean(imp <= t)
        d = abs(frr - far)
        if d < best:
            best, thr, eer = d, t, (frr + far) / 2
    return eer, thr


def rates_at(gen, imp, thr):
    return float(np.mean(np.asarray(gen) > thr)), float(np.mean(np.asarray(imp) <= thr))


def _within_sigma(X, enroll_sess):
    E = X[:, enroll_sess, :, :]                       # P,Se,K,D
    m = E.mean(axis=(1, 2), keepdims=True)
    return np.sqrt(((E - m) ** 2).mean(axis=(0, 1, 2)) + 1e-9)


def scores_person(X, p, tmpl, sigma, test_sess, others):
    gen = np.sqrt((((X[p][test_sess].reshape(-1, X.shape[-1]) - tmpl) / sigma) ** 2).mean(axis=1))
    imp = []
    for q in others:
        imp.append(np.sqrt((((X[q][test_sess].reshape(-1, X.shape[-1]) - tmpl) / sigma) ** 2).mean(axis=1)))
    return gen, np.concatenate(imp)


def evaluate(X, enroll_sess, test_sess, k_enroll=None, val_frac=0.3, max_imp_persons=60, rng=None, boot=200):
    """Protocolo com 3 particoes por pessoa:
       - enrollment: sessoes 'enroll_sess' (modelo do dono = media das batidas, 'k_enroll' batidas no maximo)
       - validacao : um grupo de pessoas DIFERENTE do teste escolhe o limiar global (EER da validacao)
       - teste     : outras pessoas e outras sessoes ('test_sess'); mede FRR/FAR no limiar da validacao
       Devolve dict com EER de teste, FRR/FAR no limiar da validacao e IC 95% (bootstrap por pessoa)."""
    rng = rng or np.random.default_rng(0)
    P = X.shape[0]
    perm = rng.permutation(P)
    nval = max(2, int(round(P * val_frac)))
    val, test = perm[:nval], perm[nval:]
    sigma = _within_sigma(X, enroll_sess)
    tm = {}
    for p in range(P):
        E = X[p][enroll_sess].reshape(-1, X.shape[-1])
        if k_enroll:
            E = E[:k_enroll]
        tm[p] = E.mean(axis=0)

    def group_scores(group):
        G, I, per = [], [], {}
        for p in group:
            pool = [q for q in group if q != p]
            if len(pool) > max_imp_persons:
                pool = list(rng.choice(pool, max_imp_persons, replace=False))
            g, i = scores_person(X, p, tm[p], sigma, test_sess, pool)
            G.append(g); I.append(i); per[p] = (g, i)
        return np.concatenate(G), np.concatenate(I), per

    gv, iv, _ = group_scores(val)
    eer_v, thr = eer_from_scores(gv, iv)
    gt, it, per = group_scores(test)
    frr, far = rates_at(gt, it, thr)
    eer_t, _ = eer_from_scores(gt, it)
    ests = []
    keys = list(per.keys())
    for _ in range(boot):
        pick = rng.choice(len(keys), len(keys), replace=True)
        g = np.concatenate([per[keys[j]][0] for j in pick])
        i = np.concatenate([per[keys[j]][1] for j in pick])
        ests.append(eer_from_scores(g, i)[0])
    lo, hi = np.percentile(ests, [2.5, 97.5])
    return {"eer_teste": float(eer_t), "ic95": (float(lo), float(hi)), "frr_no_limiar_val": frr, "far_no_limiar_val": far,
            "limiar": float(thr), "n_val": int(len(val)), "n_teste": int(len(test))}


def identification_accuracy(X, enroll_sess, test_sess):
    """Identificacao em conjunto fechado: a quem pertence a batida de teste? (vizinho mais proximo do modelo)"""
    P = X.shape[0]
    sigma = _within_sigma(X, enroll_sess)
    T = np.stack([X[p][enroll_sess].reshape(-1, X.shape[-1]).mean(0) for p in range(P)])   # P,D
    ok = tot = 0
    for p in range(P):
        Z = X[p][test_sess].reshape(-1, X.shape[-1])
        d = (((Z[:, None, :] - T[None]) / sigma) ** 2).mean(-1)
        ok += np.sum(d.argmin(1) == p); tot += len(Z)
    return ok / tot

"""DTW em tres versoes, para conferir as afirmacoes de APA do projeto.

full    : tabela inteira, memoria O(n*m)
rolling : so duas linhas, memoria O(m) (distancia apenas, sem caminho)
banded  : banda de Sakoe-Chiba de largura w, duas linhas de tamanho 2w+1, memoria O(w)
          (exige sequencias de mesmo tamanho; indice k = j - i + w)

Todas devolvem (distancia, celulas_calculadas, celulas_guardadas_no_pico).
Distancia local: valor absoluto da diferenca (1-D).
"""
import math

INF = math.inf


def dtw_full(a, b):
    n, m = len(a), len(b)
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    cells = 0
    for i in range(1, n + 1):
        ai = a[i - 1]
        Di, Dp = D[i], D[i - 1]
        for j in range(1, m + 1):
            c = abs(ai - b[j - 1])
            Di[j] = c + min(Dp[j], Di[j - 1], Dp[j - 1])
            cells += 1
    return D[n][m], cells, (n + 1) * (m + 1)


def dtw_rolling(a, b):
    n, m = len(a), len(b)
    prev = [INF] * (m + 1)
    prev[0] = 0.0
    cells = 0
    for i in range(1, n + 1):
        cur = [INF] * (m + 1)
        ai = a[i - 1]
        for j in range(1, m + 1):
            c = abs(ai - b[j - 1])
            cur[j] = c + min(prev[j], cur[j - 1], prev[j - 1])
            cells += 1
        prev = cur
    return prev[m], cells, 2 * (m + 1)


def dtw_banded(a, b, w):
    """Banda |i-j| <= w, duas linhas de 2w+1 celulas. Exige len(a) == len(b)."""
    n = len(a)
    if len(b) != n:
        raise ValueError("banded exige sequencias de mesmo tamanho")
    W = 2 * w + 1
    prev = [INF] * (W + 2)   # indices 0..W+1, k+1 desloca para dar folga de borda
    cur = [INF] * (W + 2)
    cells = 0
    # linha 0 (i = 0): so D[0][0] = 0, em k = w
    prev[w + 1] = 0.0
    for i in range(1, n + 1):
        cur = [INF] * (W + 2)
        ai = a[i - 1]
        for k in range(W):
            j = i + k - w            # coluna correspondente (1-indexada)
            if j < 1 or j > n:
                continue
            c = abs(ai - b[j - 1])
            diag = prev[k + 1]       # D[i-1][j-1]: mesmo k na linha anterior
            up = prev[k + 2]         # D[i-1][j]  : k+1 na linha anterior
            left = cur[k]            # D[i][j-1]  : k-1 na linha atual
            cur[k + 1] = c + min(diag, up, left)
            cells += 1
        prev = cur
    return prev[w + 1], cells, 2 * (W + 2)

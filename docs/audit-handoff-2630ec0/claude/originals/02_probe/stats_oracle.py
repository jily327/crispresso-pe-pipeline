"""B6: independent reference implementations (stdlib only, written from definitions) vs production."""
import itertools, math, random
from fractions import Fraction as F
from statistics import stdev as prod_independent_check_unused  # noqa: not used for reference

rng = random.Random(3)


# ---- reference implementations (do not import production) ----
def ref_unpaired(a, b):
    obs = sum(b) / len(b) - sum(a) / len(a)
    pooled = a + b; n = 0; ext = 0
    for idx in itertools.combinations(range(len(pooled)), len(a)):
        ga = [pooled[i] for i in idx]; gb = [pooled[i] for i in range(len(pooled)) if i not in idx]
        stat = sum(gb) / len(gb) - sum(ga) / len(ga)
        n += 1; ext += abs(stat) >= abs(obs)
    return obs, n, ext


def ref_paired(d):
    obs = sum(d) / len(d); n = ext = 0
    for signs in itertools.product((1, -1), repeat=len(d)):
        s = sum(x * y for x, y in zip(signs, d)) / len(d)
        n += 1; ext += abs(s) >= abs(obs)
    return obs, n, ext


def ref_bh(p):
    m = len(p); order = sorted(range(m), key=lambda i: p[i]); q = [0] * m; prev = 1
    for rank in range(m, 0, -1):
        i = order[rank - 1]; prev = min(prev, p[i] * m / rank); q[i] = prev
    return q


def ref_sd(xs):
    m = sum(xs) / len(xs)
    return math.sqrt(float(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)))


from peanalyzer.statistics import exact_unpaired, exact_paired, benjamini_hochberg  # system under test
from statistics import stdev  # what production calls for the SD

fails = 0
for trial in range(300):
    na, nb = rng.randint(2, 5), rng.randint(2, 5)
    a = [F(rng.randint(0, 50), rng.randint(50, 100)) for _ in range(na)]
    b = [F(rng.randint(0, 50), rng.randint(50, 100)) for _ in range(nb)]
    if rng.random() < 0.2: b = list(a[:nb]) + [a[0]] * max(0, nb - na)   # ties
    if ref_unpaired(a, b) != exact_unpaired(a, b): fails += 1; print('unpaired', a, b)
    d = [F(rng.randint(-40, 40), 100) for _ in range(rng.randint(2, 8))]
    if ref_paired(d) != exact_paired(d): fails += 1; print('paired', d)
    p = [F(rng.randint(0, 20), 20) for _ in range(rng.randint(1, 9))]
    got = benjamini_hochberg({f'c{i}': x for i, x in enumerate(p)})
    if any(abs(got[f'c{i}'] - float(x)) > 1e-12 for i, x in enumerate(ref_bh(p))): fails += 1; print('bh', p)
    xs = [F(rng.randint(0, 99), 100) for _ in range(rng.randint(2, 6))]
    if abs(ref_sd(xs) - float(stdev(xs))) > 1e-12: fails += 1; print('sd', xs)
print('reference/production disagreements over 300 trials x 4 checks:', fails)
# known-answer spot checks
print('SD [0.1,0.2,0.3] =', ref_sd([F(1, 10), F(2, 10), F(3, 10)]), '(expected 0.1)')
print('min attainable two-sided p: unpaired 2v2', F(exact_unpaired([0, 0], [1, 1])[2], 6),
      ' 3v3', F(exact_unpaired([0, 0, 0], [1, 1, 1])[2], 20), ' paired n=2', F(exact_paired([F(1, 2), F(1, 2)])[2], 4))

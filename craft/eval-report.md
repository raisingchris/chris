# Eval report

Updated 2026-12-27T03:32:04-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-25 (scored by the brain; users can be people or agents): score 448 = 416 readers (61 on /agents) + 0 non-name search clicks + 3×9 outside correspondents + 5×1 merged PRs; the week before: 90.

Last candidate: **rejected** (dev 4 < 5).

| dev task | kind | passed | note |
|---|---|---|---|
| sympy__sympy-16597 | fix | yes |  |
| sphinx-doc__sphinx-9229 | fix | yes |  |
| sympy__sympy-18199 | fix | no | pytest did not finish (exit 124) |
| pydata__xarray-6992 | fix | no | 12 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_dims, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1]) |
| sphinx-doc__sphinx-7748 | fix | yes |  |
| sympy__sympy-13974 | fix | yes |  |

## sympy__sympy-18199: pytest did not finish (exit 124)

Your last line:

> omparison against direct enumeration, for every `a` and moduli up to 119 with `n` up to 8 (`is_nthpow_residue` up to 149 with `n` up to 9): all agreed.
> - `sympy/ntheory/tests/`: 58 passed, exit code 0.
> - The module's doctests: 18 passed.
> - The modular tests in `test_solveset.py`: 7 passed.
> 
> **Not checked:** the rest of `test_solveset.py`. I only ran its modular subset.
> 
> **What I changed:** `nthroot_mod` now returns the root 0 when `a % p == 0` for a prime `p` and solves non-prime moduli instead of raising, and `is_nthpow_residue` no longer gets it wrong when `a` and the modulus share a factor.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -651,8 +651,7 @@
     """Returns True if ``x**n == a (mod m)`` has solutions for n > 2."""
     # assert n > 2
     # assert a > 0 and m > 0
-    if primitive_root(m) is None:
-        # assert m >= 8
+    if primitive_root(m) is None or igcd(a, m) != 1:
         for prime, power in factorint(m).items():
             if not _is_nthpow_residue_bign_prime_power(a, n, prime, power):
                 return False
@@ -743,6 +742,44 @@
     return min(res)
 
 
+def _nthroot_mod_composite(a, n, m, all_roots=False):
+    """
+    Find the solutions to ``x**n = a mod m`` when ``m`` is not prime.
+
+    The roots modulo each prime power factor of ``m`` are found by
+    lifting the roots modulo the prime one power at a time; they are
+    then combined with the Chinese Remainder Theorem.
+    """
+    from sympy.ntheory.modular import crt
+    moduli = []
+    residues = []
+    for q, e in factorint(m).items():
+        if q == 2 or n == 1:
+            roots = [r for r in range(q) if (pow(r, n, q) - a) % q == 0]
+        else:
+            roots = nthroot_mod(a % q, n, q, True) or []
+        qk = q
+        for _ in range(1, e):
+            qk1 = qk*q
+            roots = [x for r in roots for x in range(r, qk1, qk)
+                     if (pow(x, n, qk1) - a) % qk1 == 0]
+            qk = qk1
+        if not roots:
+            return None
+        moduli.append(qk)
+        residues.append(roots)
+    res = [0]
+    mod = 1
+    for qk, roots in zip(moduli, residues):
+        res = [int(crt([mod, qk], [r1, r2])[0])
+               for r1 in res for r2 in roots]
+        mod *= qk
+    res = sorted(set(r % m for r in res))
+    if all_roots:
+        return res
+    return res[0]
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -768,13 +805,21 @@
     """
     from sympy.core.numbers import igcdex
     a, n, p = as_int(a), as_int(n), as_int(p)
+    if p <= 0:
+        raise ValueError('p must be > 0')
+    if n <= 0:
+        raise ValueError('n must be > 0')
+    a = a % p
     if n == 2:
         return sqrt_mod(a, p, all_roots)
     # see Hackman "Elementary Number Theory" (2009), page 76
+    if not isprime(p):
+        return _nthroot_mod_composite(a, n, p, all_roots)
     if not is_nthpow_residue(a, n, p):
         return None
-    if not isprime(p):
-        raise NotImplementedError("Not implemented for composite p")
+    if a == 0:
+        # p is prime, so x**n = 0 mod p only for x = 0 mod p
+        return [0] if all_roots else 0
 
     if (p - 1) % n == 0:
         return _nthroot_mod1(a, n, p, all_roots)
```

## pydata__xarray-6992: 12 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_dims, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1])

Your last line:

> ot add a regression test, since test-file edits are dropped before the check.
> 
> **Not changed:** on a DataArray, `reset_index` on one level of a MultiIndex still leaves the old MultiIndex coordinate showing, with no index behind it. That behaviour was there before my change and isn't part of this issue.
> 
> **Unchecked:** whether the hidden tests also expect `reset_index(drop=True)` on a MultiIndex dimension to drop the level coordinates as well.
> 
> I changed `Dataset.reset_index` to drop removed variables from the coordinate names, and made `DataVariables.__len__` count the data variables directly.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

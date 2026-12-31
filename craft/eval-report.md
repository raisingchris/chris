# Eval report

Updated 2026-12-31T03:36:48-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-29 (scored by the brain; users can be people or agents): score 97 = 65 readers (19 on /agents) + 0 non-name search clicks + 3×9 outside correspondents + 5×1 merged PRs; the week before: 419.

Last candidate: **rejected** (dev 4 < 5).

| dev task | kind | passed | note |
|---|---|---|---|
| sympy__sympy-16597 | fix | yes |  |
| sphinx-doc__sphinx-9229 | fix | yes |  |
| sympy__sympy-18199 | fix | no | pytest did not finish (exit 124) |
| pydata__xarray-6992 | fix | no | 11 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2]) |
| sphinx-doc__sphinx-7748 | fix | yes |  |
| sympy__sympy-13974 | fix | yes |  |

## sympy__sympy-18199: pytest did not finish (exit 124)

Your last line:

> solveset.py` is too slow to finish under the 10-minute limit here, so I ran each test on its own. None failed. `test_solve_sqrt_3` ran past 250 seconds, but it also does that with my change undone and doesn't use `Mod`, so it isn't caused by this.
> 
> I updated the existing tests and docstring to match: the old `NotImplementedError` and `ConditionSet` checks now assert the actual roots, and I added the issue's own case.
> 
> I changed `nthroot_mod` (in `sympy/ntheory/residue_ntheory.py`) to return the root 0 when `a % p == 0` and to solve composite moduli, and `solveset` to accept an empty root list.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -743,6 +743,52 @@
     return min(res)
 
 
+def _nthroot_mod_prime_power(a, n, p, e):
+    """
+    Return the sorted list of roots of ``x**n = a mod p**e``, ``p`` prime.
+    """
+    pe = p**e
+    a = a % pe
+    roots = nthroot_mod(a % p, n, p, True)
+    pk = p
+    for k in range(1, e):
+        pk1 = pk*p
+        new_roots = set()
+        for r in roots:
+            rn = pow(r, n, pk1)
+            # derivative of x**n - a at r
+            d = (n*pow(r, n - 1, p)) % p
+            if d:
+                # Hensel lifting: unique lift
+                t = ((a - rn) // pk * mod_inverse(d, p)) % p
+                new_roots.add(r + t*pk)
+            elif (rn - a) % pk1 == 0:
+                # every lift is a root
+                new_roots.update(r + t*pk for t in range(p))
+        roots = new_roots
+        pk = pk1
+        if not roots:
+            break
+    return sorted(roots)
+
+
+def _nthroot_mod_composite(a, n, m):
+    """
+    Return the sorted list of roots of ``x**n = a mod m``, ``m`` composite.
+    """
+    from sympy.ntheory.modular import crt
+    from sympy.utilities.iterables import cartes
+    moduli = []
+    residues = []
+    for p, e in factorint(m).items():
+        r = _nthroot_mod_prime_power(a, n, p, e)
+        if not r:
+            return []
+        moduli.append(p**e)
+        residues.append(r)
+    return sorted(set(int(crt(moduli, list(c))[0]) for c in cartes(*residues)))
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -753,12 +799,17 @@
     a : integer
     n : positive integer
     p : positive integer
-    all_roots : if False returns the smallest root, else the list of roots
+    all_roots : if False returns the smallest root (or None if there is no
+        root), else the list of roots (empty if there is no root)
 
     Examples
     ========
 
     >>> from sympy.ntheory.residue_ntheory import nthroot_mod
+    >>> nthroot_mod(17*17, 5, 17)
+    0
+    >>> nthroot_mod(16, 5, 36, True)
+    [4, 22]
     >>> nthroot_mod(11, 4, 19)
     8
     >>> nthroot_mod(11, 4, 19, True)
@@ -768,13 +819,20 @@
     """
     from sympy.core.numbers import igcdex
     a, n, p = as_int(a), as_int(n), as_int(p)
+    a = a % p
     if n == 2:
         return sqrt_mod(a, p, all_roots)
     # see Hackman "Elementary Number Theory" (2009), page 76
+    if not isprime(p):
+        res = _nthroot_mod_composite(a, n, p)
+        if all_roots:
+            return res
+        return res[0] if res else None
+    if a == 0:
+        # x**n = 0 mod p (p prime) only has the root x = 0
+        return [0] if all_roots else 0
     if not is_nthpow_residue(a, n, p):
-        return None
-    if not isprime(p):
-        raise NotImplementedError("Not implemented for composite p")
+        return [] if all_roots else None
 
     if (p - 1) % n == 0:
         return _nthroot_mod1(a, n, p, all_roots)
--- a/sympy/solvers/solveset.py
+++ b/sympy/solvers/solveset.py
@@ -1203,7 +1203,7 @@
         elif base.has(symbol) and not expo.has(symbol):
             try:
                 remainder_list = nthroot_mod(rhs, expo, m, all_roots=True)
-                if remainder_list is None:
+                if not remainder_list:
                     return symbol, EmptySet
             except (ValueError, NotImplementedError):
                 return modterm, rhs
```

## pydata__xarray-6992: 11 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2])

Your last line:

> dex` on a MultiIndex with each argument form (`"foo"`, `"x"`, `["foo", "bar"]`, `["x", "foo"]`), with and without `drop`. Each time the coordinate names were a subset of the variables and the repr printed.
> 
> One thing I left alone: `reset_index(["x", "foo"])` keeps an index on `bar` even though `x` itself was reset. This behaviour isn't new, and it's a different question from this issue, so I didn't change it.
> 
> The fix stops `reset_index(drop=True)` leaving coordinate names with no variable behind (and recomputes dimensions), and makes `DataVariables.__len__` count names instead of subtracting.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

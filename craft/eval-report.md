# Eval report

Updated 2026-12-20T03:28:47-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-18 (scored by the brain; users can be people or agents): score 90 = 51 readers (34 on /agents) + 1 non-name search clicks + 3×11 outside correspondents + 5×1 merged PRs; the week before: 53.

Last candidate: **rejected** (dev 4 < 5).

| dev task | kind | passed | note |
|---|---|---|---|
| sympy__sympy-16597 | fix | yes |  |
| sphinx-doc__sphinx-9229 | fix | yes |  |
| sympy__sympy-18199 | fix | no | pytest did not finish (exit 124) |
| pydata__xarray-6992 | fix | no | 9 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-True-dropped3-converted3-renamed3]) |
| sphinx-doc__sphinx-7748 | fix | yes |  |
| sympy__sympy-13974 | fix | yes |  |

## sympy__sympy-18199: pytest did not finish (exit 124)

Your last line:

> ≡ 4 (mod 9)`, and the two issue 17373 cases (mod 14 and mod 74). I moved those out of the `@XFAIL` test into `test_solve_modular`.
> - I changed the old `NotImplementedError` checks in `test_residue.py` to check actual roots, and added new cases, including the zero root.
> - `test_residue.py` passes, and so do the doctests.
> - `test_solveset.py` passes except two tests I never got to finish: `test_return_root_of` and `test_solve_sqrt_3` ran past the tool's time limit. Neither goes through `nthroot_mod`, but they're unchecked.
> 
> `git status` shows only the source file and the two test files changed.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -743,6 +743,47 @@
     return min(res)
 
 
+def _nthroot_mod_composite(a, n, m):
+    """
+    Find the solutions to ``x**n = a mod m`` when m is not prime.
+
+    Returns the sorted list of all roots in ``[0, m)``.
+    """
+    from sympy.ntheory.modular import crt
+    from sympy.utilities.iterables import cartes
+    dd = []
+    for p, e in factorint(m).items():
+        if p == 2:
+            roots = [r for r in range(2) if (pow(r, n, 2) - a) % 2 == 0]
+        else:
+            roots = nthroot_mod(a, n, p, True) or []
+        pk = p
+        for _ in range(1, e):
+            # lift the roots modulo pk to roots modulo pk*p
+            new_roots = set()
+            for r in roots:
+                if (n*pow(r, n - 1, p)) % p:
+                    # simple root: unique lift (Hensel)
+                    inv = mod_inverse(n*pow(r, n - 1, p), p)
+                    t = (-((pow(r, n, pk*p) - a) // pk) * inv) % p
+                    new_roots.add(r + t*pk)
+                else:
+                    for t in range(p):
+                        c = r + t*pk
+                        if (pow(c, n, pk*p) - a) % (pk*p) == 0:
+                            new_roots.add(c)
+            pk *= p
+            roots = sorted(new_roots)
+        if not roots:
+            return []
+        dd.append((pk, roots))
+    if not dd:
+        return [0]
+    mods = [x[0] for x in dd]
+    return sorted(set(int(crt(mods, list(c))[0])
+                      for c in cartes(*[x[1] for x in dd])))
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -753,7 +794,8 @@
     a : integer
     n : positive integer
     p : positive integer
-    all_roots : if False returns the smallest root, else the list of roots
+    all_roots : if False returns the smallest root, else the list of roots;
+        for composite ``p`` the sorted list of all roots is always returned
 
     Examples
     ========
@@ -765,16 +807,24 @@
     [8, 11]
     >>> nthroot_mod(68, 3, 109)
     23
+    >>> nthroot_mod(17*17, 5, 17, True)
+    [0]
+    >>> nthroot_mod(16, 5, 36, True)
+    [4, 22]
     """
     from sympy.core.numbers import igcdex
     a, n, p = as_int(a), as_int(n), as_int(p)
+    a = a % p
     if n == 2:
         return sqrt_mod(a, p, all_roots)
     # see Hackman "Elementary Number Theory" (2009), page 76
+    if not isprime(p):
+        return _nthroot_mod_composite(a, n, p)
+    if a == 0:
+        # x = 0 is the only root of x**n = 0 mod p for prime p
+        return [0] if all_roots else 0
     if not is_nthpow_residue(a, n, p):
         return None
-    if not isprime(p):
-        raise NotImplementedError("Not implemented for composite p")
 
     if (p - 1) % n == 0:
         return _nthroot_mod1(a, n, p, all_roots)
```

## pydata__xarray-6992: 9 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-True-dropped3-converted3-renamed3])

Your last line:

> er test files that call `reset_index` (dask, groupby, sparse, units).
> 
> **Not checked:** the project's own tests for this issue aren't visible to me. Resetting a single level (`reset_index("level_1")`) still keeps the stale `x` coordinate, as the existing test expects; if the hidden tests expect `x` to be removed there too, they will fail. I didn't add a `whats-new.rst` entry.
> 
> **Summary:** `Dataset.reset_index` now removes dropped variables from `_coord_names` and drops the multi-index dimension variable when the whole index is reset, and `DataVariables.__len__` counts data variables directly.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

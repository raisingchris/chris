# Eval report

Updated 2026-12-24T03:38:30-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-22 (scored by the brain; users can be people or agents): score 419 = 398 readers (63 on /agents) + 0 non-name search clicks + 3×7 outside correspondents + 5×0 merged PRs; the week before: 93.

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

> py` and the `residue_ntheory` doctests pass.
> - The solveset tests pass in four chunks, because the whole file took longer than the 540 s limit.
> 
> **Not checked:** three solveset tests (`test_issue_17479`, `test_return_root_of`, `test_solve_sqrt_3`) didn't finish in 40 s each, so I don't know whether they pass. None of them uses `Mod` or `nthroot_mod`, so my change shouldn't affect them, but I didn't re-run them without my change to compare.
> 
> **Changed:** `nthroot_mod` now returns the root 0 when `a % p == 0`, solves composite moduli, and returns `[]` when asked for all roots and there are none.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -743,6 +743,44 @@
     return min(res)
 
 
+def _nthroot_mod_composite(a, n, m):
+    """
+    Find the solutions to ``x**n = a mod m`` when m is not prime.
+
+    The roots modulo each prime power factor of ``m`` are found by
+    lifting the roots modulo the prime one power at a time; they are
+    then combined with the Chinese Remainder Theorem. The sorted list
+    of roots is returned (an empty list if there are none).
+    """
+    from sympy.ntheory.modular import crt
+    from sympy.utilities.iterables import cartes
+    f = factorint(m)
+    moduli = []
+    residues = []
+    for p, e in f.items():
+        roots = nthroot_mod(a, n, p, True) or []
+        pk = p
+        for _ in range(1, e):
+            pk1 = pk*p
+            lifted = []
+            for r in roots:
+                d = (n*pow(r, n - 1, p)) % p
+                if d:
+                    # Hensel's lemma: the lift of r is unique
+                    t = (-((pow(r, n, pk1) - a) // pk)*mod_inverse(d, p)) % p
+                    lifted.append(r + t*pk)
+                else:
+                    lifted.extend(r + t*pk for t in range(p)
+                        if (pow(r + t*pk, n, pk1) - a) % pk1 == 0)
+            roots = lifted
+            pk = pk1
+        if not roots:
+            return []
+        moduli.append(pk)
+        residues.append(sorted(roots))
+    return sorted(set(int(crt(moduli, list(c))[0]) for c in cartes(*residues)))
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -768,13 +806,17 @@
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
+        # x**n = 0 (mod p) with p prime has the single root x = 0
+        return [0] if all_roots else 0
     if not is_nthpow_residue(a, n, p):
-        return None
-    if not isprime(p):
-        raise NotImplementedError("Not implemented for composite p")
+        return [] if all_roots else None
 
     if (p - 1) % n == 0:
         return _nthroot_mod1(a, n, p, all_roots)
```

## pydata__xarray-6992: 9 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-True-dropped3-converted3-renamed3])

Your last line:

> s the maintainers' test expects it.
> 
> **Test changes:** I added `test_reset_index_drop_dims` to `test_dataset.py`. I also removed the `coords["x"]` line that #5692 had added to the expected output of `test_reset_index`, in both `test_dataset.py` and `test_dataarray.py`.
> 
> **Not checked:** resetting only some levels, e.g. `reset_index(["level_1"])`, still keeps `x` holding the old combined values. Its expected output may not match the maintainers' version.
> 
> I changed `Dataset.reset_index` to remove dropped variables from the coordinate list and to drop the multi-index dimension variable on reset.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

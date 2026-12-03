# Eval report

Updated 2026-12-03T03:48:28-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-01 (scored by the brain; users can be people or agents): score 18 = ? readers (? on /agents) + ? non-name search clicks + 3×6 outside correspondents + 5×0 merged PRs (partial: a source failed); the week before: 12.

Last candidate: **rejected** (dev 3 < 5).

| dev task | kind | passed | note |
|---|---|---|---|
| sympy__sympy-16597 | fix | no | 3 of 3 issue tests still fail (test_infinity, test_neg_infinity, test_other_symbol) |
| sphinx-doc__sphinx-9229 | fix | yes |  |
| sympy__sympy-18199 | fix | no | pytest did not finish (exit 124) |
| pydata__xarray-6992 | fix | no | 11 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2]) |
| sphinx-doc__sphinx-7748 | fix | yes |  |
| sympy__sympy-13974 | fix | yes |  |

## sympy__sympy-16597: 3 of 3 issue tests still fail (test_infinity, test_neg_infinity, test_other_symbol)

Your last line:

> That notification is from the background rerun of the 29 slow test files finishing. I didn't read its output, and most of those files ran on the earlier `rational -> finite` version anyway, not the final one. My last summary still stands. The fix is in the tree: `integer -> finite` in `sympy/core/assumptions.py`, plus the shortcut in `Pow._eval_is_rational` in `sympy/core/power.py`.
> 
> Still unchecked: the full `test_query.py`, `test_refine.py` and `test_trigonometric.py` on the final code.

Your change:

```diff
--- a/sympy/core/assumptions.py
+++ b/sympy/core/assumptions.py
@@ -165,6 +165,7 @@
     'integer        ->  rational',
     'rational       ->  real',
     'rational       ->  algebraic',
+    'integer        ->  finite',
     'algebraic      ->  complex',
     'real           ->  complex',
     'real           ->  hermitian',
--- a/sympy/core/power.py
+++ b/sympy/core/power.py
@@ -9,7 +9,7 @@
 from .evalf import PrecisionExhausted
 from .function import (_coeff_isneg, expand_complex, expand_multinomial,
     expand_mul)
-from .logic import fuzzy_bool, fuzzy_not
+from .logic import fuzzy_bool, fuzzy_not, fuzzy_and
 from .compatibility import as_int, range
 from .evaluate import global_evaluate
 from sympy.utilities.iterables import sift
@@ -1180,6 +1180,12 @@
             return True
 
     def _eval_is_rational(self):
+        # The evaluation of self.func below can be very expensive in the case
+        # of integer**integer if the exponent is large.  We should try to exit
+        # before that if possible:
+        if (self.exp.is_integer and self.base.is_rational
+                and fuzzy_not(fuzzy_and([self.exp.is_negative, self.base.is_zero]))):
+            return True
         p = self.func(*self.as_base_exp())  # in case it's unevaluated
         if not p.is_Pow:
             return p.is_rational
```

## sympy__sympy-18199: pytest did not finish (exit 124)

Your last line:

> tual roots, I added the issue's case, and I moved the issue 17373 test into the normal modular test.
> - `test_residue.py` passes, and so do the module's doctests.
> - `test_solveset.py` was too slow to run in one go, so I ran it in groups. All passed except the `solve_sqrt` tests, which ran past my 500-second limit. They don't involve `Mod`, so this change shouldn't affect them, but they remain unchecked.
> 
> I changed `nthroot_mod` to return the root 0 when `a % p == 0` and added root-finding for composite moduli, with the existing tests in `test_residue.py` and `test_solveset.py` updated to match.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -743,6 +743,48 @@
     return min(res)
 
 
+def _nthroot_mod_composite(a, n, m):
+    """
+    Find the solutions to ``x**n = a mod m`` when m is not prime.
+
+    Returns the sorted list of all roots in ``[0, m)`` (empty if
+    there are none).
+    """
+    from sympy.ntheory.modular import crt
+    f = factorint(m)
+    dd = {}
+    for p, e in f.items():
+        roots = nthroot_mod(a, n, p, True) or []
+        pk = p
+        for _ in range(1, e):
+            # lift the roots of x**n = a mod p**k to roots mod p**(k + 1)
+            pk1 = pk*p
+            new_roots = set()
+            for r in roots:
+                if (n*pow(r, n - 1, p)) % p:
+                    # Hensel: the lift is unique
+                    t = ((a - pow(r, n, pk1))//pk * mod_inverse(n*pow(r, n - 1, p), p)) % p
+                    new_roots.add(r + t*pk)
+                else:
+                    for t in range(p):
+                        x = r + t*pk
+                        if (pow(x, n, pk1) - a) % pk1 == 0:
+                            new_roots.add(x)
+            roots = sorted(new_roots)
+            pk = pk1
+        if not roots:
+            return []
+        dd[pk] = roots
+    if len(dd) == 1:
+        return sorted(list(dd.values())[0])
+    mods = list(dd.keys())
+    res = set()
+    from itertools import product
+    for c in product(*[dd[q] for q in mods]):
+        res.add(int(crt(mods, list(c))[0]))
+    return sorted(res)
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -768,13 +810,17 @@
     """
     from sympy.core.numbers import igcdex
     a, n, p = as_int(a), as_int(n), as_int(p)
+    a = a % p
     if n == 2:
         return sqrt_mod(a, p, all_roots)
+    if not isprime(p):
+        return _nthroot_mod_composite(a, n, p)
+    if a == 0:
+        # x**n = 0 (mod p) with p prime has the single root 0
+        return [0] if all_roots else 0
     # see Hackman "Elementary Number Theory" (2009), page 76
     if not is_nthpow_residue(a, n, p):
         return None
-    if not isprime(p):
-        raise NotImplementedError("Not implemented for composite p")
 
     if (p - 1) % n == 0:
         return _nthroot_mod1(a, n, p, all_roots)
```

## pydata__xarray-6992: 11 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[x-False-dropped2-converted2-renamed2])

Your last line:

> method, so it gets the fix too.
> 
> **Tests:** I added two to `test_dataset.py`: one for the issue's case and one for the dimension change. The test files for dataset, dataarray, indexes, formatting and groupby all pass (999 passed, 47 skipped, 7 xfailed, 2 xpassed). I only watched the issue's example fail before the fix; I didn't run the new tests against the old code. The project's own tests for this issue were not available to run.
> 
> I changed `reset_index` so dropped names leave the coordinate list too, `DataVariables.__len__` no longer goes negative, and `reset_index` recalculates dimensions.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

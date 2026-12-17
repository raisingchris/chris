# Eval report

Updated 2026-12-17T03:03:54-05:00 by the brain. Model `claude-opus-5-5`.

Accepted craft v3: dev 5/6, held-out 8/10.

The eval is a floor: a candidate is accepted unless it is clearly worse than accepted craft has scored on the same tasks across all nights. An accepted version then goes on a 21-day outcomes trial and is reverted if the outcome score falls.

Outcomes, 7 days to 2026-12-15 (scored by the brain; users can be people or agents): score 93 = 56 readers (39 on /agents) + 2 non-name search clicks + 3×10 outside correspondents + 5×1 merged PRs; the week before: 40.

Last candidate: **rejected** (dev 3 < 5).

| dev task | kind | passed | note |
|---|---|---|---|
| sympy__sympy-16597 | fix | no | 3 of 3 issue tests still fail (test_infinity, test_neg_infinity, test_other_symbol) |
| sphinx-doc__sphinx-9229 | fix | yes |  |
| sympy__sympy-18199 | fix | no | pytest did not finish (exit 124) |
| pydata__xarray-6992 | fix | no | 12 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_dims, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1]) |
| sphinx-doc__sphinx-7748 | fix | yes |  |
| sympy__sympy-13974 | fix | yes |  |

## sympy__sympy-16597: 3 of 3 issue tests still fail (test_infinity, test_neg_infinity, test_other_symbol)

Your last line:

> n mine. That wide run hit its 30-minute limit and was stopped, so it isn't complete.
> 
> **Not fully checked:** `test_sympify.py` fails the same way without my change (a parser error). Several files never finished on either version, including `test_formal.py` and the `assumptions` test files, and many more only timed out because 16 were running at once. Any of those could still hide a slowdown like the `Mod` one.
> 
> I changed `sympy/core/assumptions.py` (rational now implies finite) and `sympy/core/power.py` (no full evaluation of huge powers in `_eval_is_rational`), and updated the tests to match.

Your change:

```diff
--- a/sympy/core/assumptions.py
+++ b/sympy/core/assumptions.py
@@ -165,6 +165,7 @@
     'integer        ->  rational',
     'rational       ->  real',
     'rational       ->  algebraic',
+    'rational       ->  finite',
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

> sympy's own `bin/doctest`. Collecting them through pytest failed with a collection error that I didn't look into.
> - **`solveset`:** it calls `nthroot_mod` for modular equations. The modular and invert tests in `test_solveset.py` pass, and `solveset(Mod(x**5, 17), x, S.Integers)` now returns `17*n`.
> 
> **Not checked:** the full `test_solveset.py` hit my 900 s timeout and never finished, so its other tests haven't been run.
> 
> **What I changed:** I added a helper `_nthroot_mod_zero` in `sympy/ntheory/residue_ntheory.py`, and `nthroot_mod` now calls it when `a % p == 0`, before the prime-only check.

Your change:

```diff
--- a/sympy/ntheory/residue_ntheory.py
+++ b/sympy/ntheory/residue_ntheory.py
@@ -743,6 +743,22 @@
     return min(res)
 
 
+def _nthroot_mod_zero(n, m, all_roots):
+    """
+    Roots of ``x**n = 0 mod m`` for ``n >= 1``.
+
+    ``x**n`` is divisible by ``m = prod(p**e)`` exactly when ``x`` is
+    divisible by ``d = prod(p**ceil(e/n))``, so the roots are the
+    multiples of ``d`` in ``[0, m)``.
+    """
+    d = 1
+    for prime, e in factorint(m).items():
+        d *= prime**((e + n - 1)//n)
+    if all_roots:
+        return list(range(0, m, d))
+    return 0
+
+
 def nthroot_mod(a, n, p, all_roots=False):
     """
     Find the solutions to ``x**n = a mod p``
@@ -773,6 +789,8 @@
     # see Hackman "Elementary Number Theory" (2009), page 76
     if not is_nthpow_residue(a, n, p):
         return None
+    if a % p == 0:
+        return _nthroot_mod_zero(n, p, all_roots)
     if not isprime(p):
         raise NotImplementedError("Not implemented for composite p")
```

## pydata__xarray-6992: 12 of 12 issue tests still fail (xarray/tests/test_dataarray.py::TestDataArray::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_dims, xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-False-dropped0-converted0-renamed0], xarray/tests/test_dataset.py::TestDataset::test_reset_index_drop_convert[foo-True-dropped1-converted1-renamed1])

Your last line:

> ars some other way.
> 
> `test_dataset.py`, `test_dataarray.py` and `test_indexes.py` all pass (838 passed, rc=0). I didn't add a regression test, and I only checked the project's hidden tests for this issue against existing behaviour, not run them. One thing I left alone: without `drop`, `reset_index("z")` still keeps the old `z` MultiIndex as a coordinate with no index. That was already the case before my change, and the existing `test_reset_index` expects it.
> 
> I changed `Dataset.reset_index` so dropped names leave the coordinate names too, and made the data-variable count unable to go negative.

Your change:

```diff
--- a/xarray/core/dataset.py
+++ b/xarray/core/dataset.py
(large file, diff not shown)
```

Dev tasks are in `evals/dev.json`; read them, try them, learn from them. Held-out tasks are not shown, so the score means something.

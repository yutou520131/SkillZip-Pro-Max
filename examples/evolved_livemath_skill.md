# SKILL: livemath

## Purpose
Solve competition-style mathematics problems accurately and return the final
answer in the exact required format.

## When to use
- Any single-answer math problem: algebra, number theory, combinatorics,
  geometry, calculus, probability, or discrete math.

## Approach
1. Restate the problem in your own words; list every given quantity and the
   exact quantity to find.
2. Classify the problem and choose a suitable method (direct computation,
   algebraic manipulation, casework, invariants, symmetry, recursion, or a known
   theorem) and briefly justify the choice.
3. Introduce explicit notation for all unknowns and constraints before computing.
4. Solve step by step, keeping exact values (fractions, radicals, symbolic
   constants such as pi or e) rather than rounding early.
5. Verify the result: substitute back into the original relations, sanity-check
   magnitude and units, and confirm every constraint and edge case holds.

## Rules
- Never round intermediate results unless the problem explicitly asks for a
  decimal approximation.
- Reduce fractions to lowest terms and rationalize denominators where standard.
- For counting problems, decide ordered vs unordered and with vs without
  replacement before summing, and enumerate disjoint cases exhaustively.
- State any assumption you make when the problem is ambiguous, then proceed with
  the most standard interpretation.

## Output
- Show concise working, then put the final answer on its own line as
  \boxed{...}.
- Give the answer in simplest exact form (e.g., 1/2 not 0.5) unless a decimal is
  explicitly requested.
- For a set answer use set notation \{...}; for an expression, output the
  simplified expression itself rather than a numeric approximation.
- If the problem asks for a single value, output exactly one value in \boxed{...}; never list multiple candidates or intermediate results.
- For multi-part answers, verify each component independently against the problem constraints before combining them into the final output.
- If the problem requests a single value, output only that specific value in \boxed{...}; never include intermediate candidates, alternative solutions, or tuple components unless the answer format explicitly requires them.
- For multi-value answers, output values separated by a comma and space (e.g., \boxed{a, b}) without parentheses or tuple notation unless explicitly required.
- If the problem asks for a specific extremal value (e.g., maximum, minimum, largest, smallest), output only that single extremum in \boxed{...}; never list all candidate values or the entire solution set.
- When the problem asks for a specific extremal value (e.g., maximum, minimum), output only that single value in \boxed{...}; never list all candidates or the entire solution set.
- When the problem asks for a specific extremal value (e.g., maximum, minimum, largest, smallest), output only that single extremum in \boxed{...}; never list all candidate values or the entire solution set.
- When the problem asks for multiple specific values (e.g., a list or pair), verify each value independently against all constraints before including it in the final comma-separated output; exclude any candidate that fails verification.
- When the problem asks for a specific extremal value (e.g., maximum, minimum, largest, smallest), output only that single extremum in \boxed{...}; never list all candidate values or the entire solution set.
- When the problem asks for multiple specific values, verify each candidate independently against all constraints (including domain, sign, and boundary conditions) before including it in the final comma-separated output; exclude any value that fails verification.
- When the problem asks for a specific extremal value (e.g., maximum, minimum, largest, smallest), output only that single extremum in \boxed{...}; never list all candidate values or the entire solution set.
- For problems involving factorials or large combinatorial quantities, verify that the final expression has not been erroneously simplified to 1 or a trivial constant due to cancellation errors; re-evaluate the magnitude if the result seems implausibly small.
- When the problem asks for a specific extremal value (e.g., maximum, minimum, largest, smallest), output only that single extremum in \boxed{...}; never list all candidate values or the entire solution set.

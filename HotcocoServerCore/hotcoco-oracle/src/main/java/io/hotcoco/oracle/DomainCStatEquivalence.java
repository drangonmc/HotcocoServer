// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import java.util.List;

/**
 * L4 Domain C: Statistical equivalence judge (paired samples, two-sided 95% confidence interval
 * compared against pre-declared equivalence margin [-epsilon, +epsilon]).
 *
 * Explicitly forbids equating "statistically non-significant" with "equivalent":
 * - Any hard conservation or range violation fails immediately.
 * - Underpowered samples (n < minSamples or CI straddling boundary) return INCONCLUSIVE, NEVER PASS.
 */
public final class DomainCStatEquivalence {

    public OracleVerdict.Decision evaluatePaired(
        final List<Double> referenceSamples,
        final List<Double> candidateSamples,
        final double minAllowedValue,
        final double maxAllowedValue,
        final double equivalenceMarginEpsilon,
        final int minRequiredSamples
    ) {
        if (referenceSamples == null || candidateSamples == null) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Domain C missing sample lists"
            );
        }
        if (referenceSamples.size() != candidateSamples.size()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Domain C unpaired sample sizes: ref=" + referenceSamples.size() + " vs cand=" + candidateSamples.size()
            );
        }
        final int n = referenceSamples.size();
        for (int i = 0; i < n; i++) {
            final double r = referenceSamples.get(i);
            final double c = candidateSamples.get(i);
            if (!Double.isFinite(r) || !Double.isFinite(c)) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain C non-finite sample at index " + i
                );
            }
            if (c < minAllowedValue || c > maxAllowedValue) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain C hard range/conservation violation at index " + i + ": " + c
                        + " outside [" + minAllowedValue + ", " + maxAllowedValue + "]"
                );
            }
        }
        if (n < minRequiredSamples || n < 2) {
            return new OracleVerdict.Decision(
                OracleVerdict.INCONCLUSIVE,
                "Domain C underpowered sample size: n=" + n + " < minRequiredSamples=" + minRequiredSamples
            );
        }

        double sum = 0.0;
        final double[] diffs = new double[n];
        for (int i = 0; i < n; i++) {
            diffs[i] = candidateSamples.get(i) - referenceSamples.get(i);
            sum += diffs[i];
        }
        final double mean = sum / n;
        double varSum = 0.0;
        for (final double d : diffs) {
            final double delta = d - mean;
            varSum += delta * delta;
        }
        final double sd = Math.sqrt(varSum / (n - 1));
        final double se = sd / Math.sqrt(n);
        // Conservative critical factor (2.045 for df>=30, 2.262 for smaller df)
        final double crit = (n >= 30) ? 2.045 : 2.262;
        final double ciLow = mean - crit * se;
        final double ciHigh = mean + crit * se;

        if (ciLow >= -equivalenceMarginEpsilon && ciHigh <= equivalenceMarginEpsilon) {
            return new OracleVerdict.Decision(
                OracleVerdict.PASS,
                String.format("Domain C equivalent: 95%% CI [%.4f, %.4f] within [-%.4f, +%.4f] (n=%d)",
                    ciLow, ciHigh, equivalenceMarginEpsilon, equivalenceMarginEpsilon, n)
            );
        }
        if (ciLow > equivalenceMarginEpsilon || ciHigh < -equivalenceMarginEpsilon) {
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_MISMATCH,
                String.format("Domain C out-of-bounds: 95%% CI [%.4f, %.4f] outside [-%.4f, +%.4f] (n=%d)",
                    ciLow, ciHigh, equivalenceMarginEpsilon, equivalenceMarginEpsilon, n)
            );
        }
        return new OracleVerdict.Decision(
            OracleVerdict.INCONCLUSIVE,
            String.format("Domain C inconclusive (CI crosses equivalence margin): [%.4f, %.4f] vs +/-%.4f (n=%d)",
                ciLow, ciHigh, equivalenceMarginEpsilon, n)
        );
    }
}

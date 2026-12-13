// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import java.util.List;

/**
 * L4 Domain C: Statistical equivalence judge (Phase 0B-R1 hardened with NIST Student-t critical values).
 *
 * Uses two-sided 95% (alpha=0.05, t_{0.975, df}) Student-t critical values tabulated from NIST
 * Engineering Statistics Handbook §1.3.6.7.2 so small degrees of freedom (e.g. df=1 -> t=12.7062)
 * never produce artificially narrow confidence intervals.
 */
public final class DomainCStatEquivalence {

    /** Exact two-sided 95% (t_{0.975, df}) Student-t critical values for df = 1..30 (index = df). */
    private static final double[] T_CRIT_95_DF_1_TO_30 = {
        Double.NaN,
        12.7062, 4.3027, 3.1824, 2.7764, 2.5706,
        2.4469,  2.3646, 2.3060, 2.2622, 2.2281,
        2.2010,  2.1788, 2.1604, 2.1448, 2.1314,
        2.1199,  2.1098, 2.1009, 2.0930, 2.0860,
        2.0796,  2.0739, 2.0687, 2.0639, 2.0595,
        2.0555,  2.0518, 2.0484, 2.0452, 2.0423
    };

    /** Returns exact (df <= 30) or conservative upper-bound (df > 30) two-sided 95% Student-t critical value. */
    public static double studentTCritical95(final int df) {
        if (df < 1) {
            throw new IllegalArgumentException("Degrees of freedom must be >= 1, got " + df);
        }
        if (df <= 30) {
            return T_CRIT_95_DF_1_TO_30[df];
        }
        if (df <= 40) {
            return 2.0423; // conservative upper bound (t_{0.975, 30})
        }
        if (df <= 60) {
            return 2.0211; // conservative upper bound (t_{0.975, 40})
        }
        if (df <= 120) {
            return 2.0003; // conservative upper bound (t_{0.975, 60})
        }
        return 1.9799; // conservative upper bound (t_{0.975, 120})
    }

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
        if (!Double.isFinite(minAllowedValue) || !Double.isFinite(maxAllowedValue) || minAllowedValue > maxAllowedValue) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Domain C invalid hard range [" + minAllowedValue + ", " + maxAllowedValue + "]"
            );
        }
        if (!Double.isFinite(equivalenceMarginEpsilon) || equivalenceMarginEpsilon <= 0.0) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Domain C invalid equivalenceMarginEpsilon: " + equivalenceMarginEpsilon
            );
        }
        final int n = referenceSamples.size();
        for (int i = 0; i < n; i++) {
            final Double rObj = referenceSamples.get(i);
            final Double cObj = candidateSamples.get(i);
            if (rObj == null || cObj == null) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Domain C null sample at index " + i
                );
            }
            final double r = rObj;
            final double c = cObj;
            if (!Double.isFinite(r) || r < minAllowedValue || r > maxAllowedValue) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Domain C illegal reference sample at index " + i + ": " + r
                        + " outside hard range [" + minAllowedValue + ", " + maxAllowedValue + "]"
                );
            }
            if (!Double.isFinite(c)) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain C non-finite candidate sample at index " + i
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
        final double crit = studentTCritical95(n - 1);
        final double ciLow = mean - crit * se;
        final double ciHigh = mean + crit * se;

        if (ciLow >= -equivalenceMarginEpsilon && ciHigh <= equivalenceMarginEpsilon) {
            return new OracleVerdict.Decision(
                OracleVerdict.PASS,
                String.format("Domain C equivalent: 95%% CI [%.4f, %.4f] (t=%.4f, df=%d) within [-%.4f, +%.4f] (n=%d)",
                    ciLow, ciHigh, crit, n - 1, equivalenceMarginEpsilon, equivalenceMarginEpsilon, n)
            );
        }
        if (ciLow > equivalenceMarginEpsilon || ciHigh < -equivalenceMarginEpsilon) {
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_MISMATCH,
                String.format("Domain C out-of-bounds: 95%% CI [%.4f, %.4f] (t=%.4f, df=%d) outside [-%.4f, +%.4f] (n=%d)",
                    ciLow, ciHigh, crit, n - 1, equivalenceMarginEpsilon, equivalenceMarginEpsilon, n)
            );
        }
        return new OracleVerdict.Decision(
            OracleVerdict.INCONCLUSIVE,
            String.format("Domain C inconclusive (CI crosses equivalence margin): [%.4f, %.4f] (t=%.4f, df=%d) vs +/-%.4f (n=%d)",
                ciLow, ciHigh, crit, n - 1, equivalenceMarginEpsilon, n)
        );
    }
}

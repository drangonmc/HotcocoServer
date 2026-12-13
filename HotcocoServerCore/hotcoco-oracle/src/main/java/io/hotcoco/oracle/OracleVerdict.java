// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import java.util.Objects;

/**
 * Unified oracle decision types across Phase 0B natural-run observation and L4 Domains A/B/C.
 */
public enum OracleVerdict {
    PASS,
    FAIL_BROKEN_CIRCUIT_REJECTED,
    FAIL_MISMATCH,
    INFRASTRUCTURE_FAILURE,
    INCONCLUSIVE;

    public record Decision(OracleVerdict verdict, String reason) {
        public Decision {
            Objects.requireNonNull(verdict, "verdict");
            Objects.requireNonNull(reason, "reason");
        }
    }
}

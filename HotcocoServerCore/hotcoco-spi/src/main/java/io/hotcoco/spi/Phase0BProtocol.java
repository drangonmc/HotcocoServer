// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

/**
 * Shared immutable constants for Phase 0B minimal natural-run observation protocol.
 * Layer 1 pure Java 25 contract (zero NMS, CraftBukkit, Bukkit, Paper, or Folia dependencies).
 */
public final class Phase0BProtocol {
    public static final String SCHEMA_VERSION = "hotcoco-phase0b-v1";
    /** Explicit execution mode tag; MUST NEVER be mislabeled as controlled stepping. */
    public static final String MODE_NATURAL_RUN_OBSERVED = "NATURAL_RUN_OBSERVED";
    /** Mandatory minimum continuous valid logical ticks for negative controls (docs/05 §2.2). */
    public static final int DEFAULT_MIN_VALID_LOGICAL_TICKS = 16;

    public enum ObservationPhase {
        REGION_TICK_START,
        EXECUTOR_PRE_TRIGGER_RECHECK,
        EXECUTOR_TRIGGER_START,
        IN_TICK_REDSTONE_EDGE,
        REGION_TICK_END
    }

    private Phase0BProtocol() {}
}

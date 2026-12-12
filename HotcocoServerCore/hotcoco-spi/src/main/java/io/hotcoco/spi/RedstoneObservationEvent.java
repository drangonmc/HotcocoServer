// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

import java.util.Objects;

/**
 * Single immutable observation event emitted in monotonic sequence order during natural-run execution.
 */
public record RedstoneObservationEvent(
    String runId,
    String caseId,
    long caseGeneration,
    long seq,
    Phase0BProtocol.ObservationPhase phase,
    long localLogicalTick,
    long redstoneGameTime,
    long regionId,
    int x,
    int y,
    int z,
    String blockId,
    int oldSignal,
    int newSignal,
    String note
) {
    public RedstoneObservationEvent {
        Objects.requireNonNull(runId, "runId");
        Objects.requireNonNull(caseId, "caseId");
        Objects.requireNonNull(phase, "phase");
        Objects.requireNonNull(blockId, "blockId");
        Objects.requireNonNull(note, "note");
    }
}

// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

import java.util.List;
import java.util.Objects;

/**
 * Immutable summary of one natural-run observation window produced solely by the read-only observer.
 */
public record ObservationWindowReport(
    String schemaVersion,
    String mode,
    String runId,
    String caseId,
    long caseGeneration,
    String expectedOutcome,
    String worldUid,
    long initialRegionId,
    boolean readinessConfirmed,
    boolean triggerConfirmed,
    boolean inputSignalObserved,
    long triggerLogicalTickT0,
    long triggerRedstoneTimeT0,
    int validLogicalTicksObserved,
    int minRequiredLogicalTicks,
    boolean topologyDiscontinuityDetected,
    boolean regionStallDetected,
    boolean tickReadinessLostDetected,
    boolean duplicateTriggerRejected,
    boolean staleAckRejected,
    boolean outputDetected,
    long outputLogicalTick,
    long outputRedstoneTime,
    int outputDelayLogicalTicks,
    int outputDelayRedstoneTicks,
    String observerFailureReason,
    List<RedstoneObservationEvent> events
) {
    public ObservationWindowReport {
        Objects.requireNonNull(schemaVersion, "schemaVersion");
        Objects.requireNonNull(mode, "mode");
        Objects.requireNonNull(runId, "runId");
        Objects.requireNonNull(caseId, "caseId");
        Objects.requireNonNull(expectedOutcome, "expectedOutcome");
        Objects.requireNonNull(worldUid, "worldUid");
        Objects.requireNonNull(observerFailureReason, "observerFailureReason");
        events = List.copyOf(Objects.requireNonNull(events, "events"));
    }
}

// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

import java.nio.file.Path;

/**
 * Strictly read-only observation boundary exposed by the observer module to the separate
 * test fixture executor.
 *
 * Notice: Every method on this port is read-only with respect to Minecraft world state
 * (it NEVER places blocks, mutates BlockEntities, or schedules gameplay edits).
 * The separate executor is solely responsible for preparing fixtures and firing START.
 */
public interface ReadOnlyObserverPort {

    /**
     * Queries deterministic single-region ownership and real block/fluid tick readiness
     * for the fixture chunk and its 3x3 chunk neighborhood. Must be called on the owner thread.
     */
    ReadinessHandshake queryReadinessOnOwnerThread(
        String runId,
        String caseId,
        long caseGeneration,
        String worldName,
        int centerChunkX,
        int centerChunkZ
    );

    /**
     * Opens a bounded read-only observation session for the given case and coordinates.
     * Does NOT modify any world state; returns false if a session with the same runId/caseId
     * already exists (preventing duplicate/stale runs).
     */
    boolean beginReadOnlyObservation(
        String runId,
        String caseId,
        long caseGeneration,
        String expectedOutcome,
        String worldName,
        int startX, int startY, int startZ,
        int inputWireX, int inputWireY, int inputWireZ,
        int repeaterX, int repeaterY, int repeaterZ,
        int outputWireX, int outputWireY, int outputWireZ,
        int acceptX, int acceptY, int acceptZ,
        int minRequiredLogicalTicks,
        Path traceJsonlOut,
        Path reportJsonOut
    );

    /**
     * Called by the separate executor on the owner thread right after START is triggered.
     * Rejects duplicate triggers and stale generations; records T0 only if START actually pulsed.
     */
    boolean acknowledgeStartTriggerOnOwnerThread(
        String runId,
        String caseId,
        long caseGeneration
    );

    /**
     * Returns true once the observer has finished collecting the full observation window
     * (or aborted early due to an infrastructure failure such as topology discontinuity).
     */
    boolean isSessionCompleted(String runId, String caseId);

    /**
     * Returns the immutable ObservationWindowReport once completed, or null if still active.
     */
    ObservationWindowReport getCompletedReport(String runId, String caseId);
}

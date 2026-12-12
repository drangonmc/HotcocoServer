// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

import java.util.List;
import java.util.Objects;

/**
 * Deterministic readiness handshake issued by the read-only observer on the owner thread.
 * Covers the fixture chunk AND its neighborhood so readiness cannot pass on mere loaded status.
 */
public record ReadinessHandshake(
    String runId,
    String caseId,
    long caseGeneration,
    boolean ready,
    String reason,
    RegionOwnershipProof primaryChunkProof,
    List<RegionOwnershipProof> neighborhoodProofs
) {
    public ReadinessHandshake {
        Objects.requireNonNull(runId, "runId");
        Objects.requireNonNull(caseId, "caseId");
        Objects.requireNonNull(reason, "reason");
        neighborhoodProofs = List.copyOf(Objects.requireNonNull(neighborhoodProofs, "neighborhoodProofs"));
    }
}

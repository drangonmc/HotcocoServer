// SPDX-License-Identifier: MIT
package io.hotcoco.spi;

import java.util.Objects;

/**
 * Immutable snapshot of single-region ownership and real block/fluid tick readiness
 * captured strictly on the region owner thread.
 */
public record RegionOwnershipProof(
    String worldUid,
    String worldName,
    long regionId,
    long tickRegionDataId,
    int chunkX,
    int chunkZ,
    boolean chunkLoaded,
    boolean isPositionTickingWithEntitiesLoaded,
    String chunkLoadLevel,
    boolean ownedByCurrentTickThread,
    long localLogicalTick,
    long redstoneGameTime,
    String ownerThreadName
) {
    public RegionOwnershipProof {
        Objects.requireNonNull(worldUid, "worldUid");
        Objects.requireNonNull(worldName, "worldName");
        Objects.requireNonNull(chunkLoadLevel, "chunkLoadLevel");
        Objects.requireNonNull(ownerThreadName, "ownerThreadName");
    }

    /** Real tick readiness requires BOTH ownership AND ServerLevel.isPositionTickingWithEntitiesLoaded. */
    public boolean isRealTickReady() {
        return chunkLoaded
            && isPositionTickingWithEntitiesLoaded
            && ownedByCurrentTickThread
            && regionId >= 0L
            && ("TICKING".equals(chunkLoadLevel) || "ENTITY_TICKING".equals(chunkLoadLevel));
    }
}

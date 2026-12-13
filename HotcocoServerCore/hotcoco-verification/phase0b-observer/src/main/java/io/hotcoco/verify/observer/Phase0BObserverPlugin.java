// SPDX-License-Identifier: GPL-3.0-or-later
package io.hotcoco.verify.observer;

import ca.spottedleaf.moonrise.common.util.CoordinateUtils;
import ca.spottedleaf.moonrise.common.util.TickThread;
import com.destroystokyo.paper.event.server.ServerTickEndEvent;
import com.destroystokyo.paper.event.server.ServerTickStartEvent;
import io.hotcoco.spi.ObservationWindowReport;
import io.hotcoco.spi.Phase0BProtocol;
import io.hotcoco.spi.ReadOnlyObserverPort;
import io.hotcoco.spi.ReadinessHandshake;
import io.hotcoco.spi.RedstoneObservationEvent;
import io.hotcoco.spi.RegionOwnershipProof;
import io.papermc.paper.threadedregions.RegionizedWorldData;
import io.papermc.paper.threadedregions.ThreadedRegionizer;
import io.papermc.paper.threadedregions.TickRegionScheduler;
import io.papermc.paper.threadedregions.TickRegions;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.TestBlockEntity;
import net.minecraft.world.level.block.state.properties.TestBlockMode;
import org.bukkit.Bukkit;
import org.bukkit.Chunk;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.block.data.AnaloguePowerable;
import org.bukkit.block.data.BlockData;
import org.bukkit.craftbukkit.CraftWorld;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.BlockRedstoneEvent;
import org.bukkit.plugin.ServicePriority;
import org.bukkit.plugin.java.JavaPlugin;

/**
 * Phase 0B Minimal Read-Only Observer Plugin (test-only, physically separated from release core U).
 *
 * STRICT INVARIANT (enforced by L1 bytecode rule R3_observer_strictly_read_only):
 * This class NEVER mutates Minecraft world state, blocks, BlockEntities, chunk tickets, or commands.
 * It only inspects region ownership, real block/fluid tick readiness (ServerLevel.isPositionTickingWithEntitiesLoaded),
 * phased tick progression (ServerTickStartEvent / BlockRedstoneEvent / ServerTickEndEvent),
 * and writes immutable JSONL + JSON observation reports.
 */
public final class Phase0BObserverPlugin extends JavaPlugin implements ReadOnlyObserverPort, Listener {

    private final Set<String> seenRunCaseKeys = ConcurrentHashMap.newKeySet();
    private final Map<String, ActiveSession> sessionsByKey = new ConcurrentHashMap<>();
    private final Map<String, ObservationWindowReport> completedReports = new ConcurrentHashMap<>();

    private static final class ActiveSession {
        final String runId;
        final String caseId;
        final long caseGeneration;
        final String expectedOutcome;
        final String worldName;
        final String worldUid;
        final int startX, startY, startZ;
        final int inputWireX, inputWireY, inputWireZ;
        final int repeaterX, repeaterY, repeaterZ;
        final int outputWireX, outputWireY, outputWireZ;
        final int acceptX, acceptY, acceptZ;
        final int fixtureChunkX;
        final int fixtureChunkZ;
        final int minRequiredLogicalTicks;
        final Path traceJsonlOut;
        final Path reportJsonOut;

        volatile boolean completed = false;
        long initialRegionId = -1L;
        boolean readinessConfirmed = false;
        boolean triggerConfirmed = false;
        boolean inputSignalObserved = false;
        long triggerLogicalTickT0 = -1L;
        long triggerRedstoneTimeT0 = -1L;
        long lastObservedLogicalTick = -1L;
        int validLogicalTicksObserved = 0;
        boolean topologyDiscontinuityDetected = false;
        boolean regionStallDetected = false;
        boolean tickReadinessLostDetected = false;
        boolean duplicateTriggerRejected = false;
        boolean staleAckRejected = false;
        boolean outputDetected = false;
        long outputLogicalTick = -1L;
        long outputRedstoneTime = -1L;
        int outputDelayLogicalTicks = -1;
        int outputDelayRedstoneTicks = -1;
        String observerFailureReason = "";
        long nextSeq = 1L;
        final List<RedstoneObservationEvent> events = new ArrayList<>();

        ActiveSession(
            final String runId,
            final String caseId,
            final long caseGeneration,
            final String expectedOutcome,
            final String worldName,
            final String worldUid,
            final int startX, final int startY, final int startZ,
            final int inputWireX, final int inputWireY, final int inputWireZ,
            final int repeaterX, final int repeaterY, final int repeaterZ,
            final int outputWireX, final int outputWireY, final int outputWireZ,
            final int acceptX, final int acceptY, final int acceptZ,
            final int minRequiredLogicalTicks,
            final Path traceJsonlOut,
            final Path reportJsonOut
        ) {
            this.runId = runId;
            this.caseId = caseId;
            this.caseGeneration = caseGeneration;
            this.expectedOutcome = expectedOutcome;
            this.worldName = worldName;
            this.worldUid = worldUid;
            this.startX = startX;
            this.startY = startY;
            this.startZ = startZ;
            this.inputWireX = inputWireX;
            this.inputWireY = inputWireY;
            this.inputWireZ = inputWireZ;
            this.repeaterX = repeaterX;
            this.repeaterY = repeaterY;
            this.repeaterZ = repeaterZ;
            this.outputWireX = outputWireX;
            this.outputWireY = outputWireY;
            this.outputWireZ = outputWireZ;
            this.acceptX = acceptX;
            this.acceptY = acceptY;
            this.acceptZ = acceptZ;
            this.fixtureChunkX = startX >> 4;
            this.fixtureChunkZ = startZ >> 4;
            this.minRequiredLogicalTicks = Math.max(Phase0BProtocol.DEFAULT_MIN_VALID_LOGICAL_TICKS, minRequiredLogicalTicks);
            this.traceJsonlOut = traceJsonlOut;
            this.reportJsonOut = reportJsonOut;
        }

        boolean watchesPos(final int x, final int y, final int z) {
            return (x == startX && y == startY && z == startZ)
                || (x == inputWireX && y == inputWireY && z == inputWireZ)
                || (x == repeaterX && y == repeaterY && z == repeaterZ)
                || (x == outputWireX && y == outputWireY && z == outputWireZ)
                || (x == acceptX && y == acceptY && z == acceptZ);
        }
    }

    @Override
    public void onEnable() {
        Bukkit.getServicesManager().register(ReadOnlyObserverPort.class, this, this, ServicePriority.Normal);
        Bukkit.getPluginManager().registerEvents(this, this);
        getLogger().info("[Phase0B-Observer] Enabled read-only observer and registered ReadOnlyObserverPort SPI");
    }

    @Override
    public void onDisable() {
        Bukkit.getServicesManager().unregisterAll(this);
        getLogger().info("[Phase0B-Observer] Disabled read-only observer");
    }

    @Override
    public ReadinessHandshake queryReadinessOnOwnerThread(
        final String runId,
        final String caseId,
        final long caseGeneration,
        final String worldName,
        final int centerChunkX,
        final int centerChunkZ
    ) {
        final World world = Bukkit.getWorld(worldName);
        if (world == null) {
            final RegionOwnershipProof missing = new RegionOwnershipProof(
                "missing", worldName, -1L, -1L, centerChunkX, centerChunkZ,
                false, false, "UNLOADED", false, -1L, -1L, Thread.currentThread().getName()
            );
            return new ReadinessHandshake(runId, caseId, caseGeneration, false, "World not found: " + worldName, missing, List.of());
        }

        final RegionOwnershipProof primary = inspectChunkReadOnly(world, centerChunkX, centerChunkZ);
        final List<RegionOwnershipProof> neighbors = new ArrayList<>(8);
        boolean allReady = primary.isRealTickReady();
        StringBuilder failReason = new StringBuilder();
        if (!primary.isRealTickReady()) {
            failReason.append("Primary chunk (").append(centerChunkX).append(",").append(centerChunkZ)
                .append(") not tick-ready (loaded=").append(primary.chunkLoaded())
                .append(", isPositionTickingWithEntitiesLoaded=").append(primary.isPositionTickingWithEntitiesLoaded())
                .append(", loadLevel=").append(primary.chunkLoadLevel())
                .append(", owned=").append(primary.ownedByCurrentTickThread()).append(")");
        }

        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                if (dx == 0 && dz == 0) {
                    continue;
                }
                final RegionOwnershipProof np = inspectChunkReadOnly(world, centerChunkX + dx, centerChunkZ + dz);
                neighbors.add(np);
                if (!np.isRealTickReady() || np.regionId() != primary.regionId()) {
                    allReady = false;
                    if (failReason.length() > 0) {
                        failReason.append("; ");
                    }
                    failReason.append("Neighbor (").append(centerChunkX + dx).append(",").append(centerChunkZ + dz)
                        .append(") ready=").append(np.isRealTickReady())
                        .append(" regionId=").append(np.regionId())
                        .append(" loadLevel=").append(np.chunkLoadLevel());
                }
            }
        }

        return new ReadinessHandshake(
            runId,
            caseId,
            caseGeneration,
            allReady,
            allReady ? "READY_SINGLE_REGION_REAL_TICK" : failReason.toString(),
            primary,
            neighbors
        );
    }

    private RegionOwnershipProof inspectChunkReadOnly(final World world, final int cx, final int cz) {
        final ServerLevel serverLevel = ((CraftWorld) world).getHandle();
        final ThreadedRegionizer.ThreadedRegion<TickRegions.TickRegionData, TickRegions.TickRegionSectionData> region =
            TickRegionScheduler.getCurrentRegion();
        final RegionizedWorldData worldData = TickRegionScheduler.getCurrentRegionizedWorldData();

        final long regionId = (region != null) ? region.id : -1L;
        final long tickRegionDataId = (region != null) ? region.getData().id : -1L;
        final long localLogicalTick = (region != null) ? region.getData().getCurrentTick() : -1L;
        final long redstoneTime = (worldData != null) ? worldData.getRedstoneGameTime() : -1L;

        final boolean owned = TickThread.isTickThreadFor(serverLevel, cx, cz)
            && Bukkit.isOwnedByCurrentRegion(world, cx, cz);
        final boolean loaded = world.isChunkLoaded(cx, cz);
        final long chunkKey = CoordinateUtils.getChunkKey(cx, cz);
        final boolean tickReady = serverLevel.isPositionTickingWithEntitiesLoaded(chunkKey);
        final String loadLevel;
        if (loaded && owned) {
            final Chunk ch = world.getChunkAt(cx, cz);
            loadLevel = ch.getLoadLevel().name();
        } else {
            loadLevel = loaded ? "LOADED_NOT_OWNED" : "UNLOADED";
        }

        return new RegionOwnershipProof(
            world.getUID().toString(),
            world.getName(),
            regionId,
            tickRegionDataId,
            cx,
            cz,
            loaded,
            tickReady,
            loadLevel,
            owned,
            localLogicalTick,
            redstoneTime,
            Thread.currentThread().getName()
        );
    }

    @Override
    public boolean beginReadOnlyObservation(
        final String runId,
        final String caseId,
        final long caseGeneration,
        final String expectedOutcome,
        final String worldName,
        final int startX, final int startY, final int startZ,
        final int inputWireX, final int inputWireY, final int inputWireZ,
        final int repeaterX, final int repeaterY, final int repeaterZ,
        final int outputWireX, final int outputWireY, final int outputWireZ,
        final int acceptX, final int acceptY, final int acceptZ,
        final int minRequiredLogicalTicks,
        final Path traceJsonlOut,
        final Path reportJsonOut
    ) {
        final String key = runId + "::" + caseId;
        if (!seenRunCaseKeys.add(key)) {
            getLogger().warning("[Phase0B-Observer] Rejected duplicate observation session: " + key);
            return false;
        }
        final World world = Bukkit.getWorld(worldName);
        final String worldUid = (world != null) ? world.getUID().toString() : "missing";
        final ActiveSession session = new ActiveSession(
            runId, caseId, caseGeneration, expectedOutcome, worldName, worldUid,
            startX, startY, startZ,
            inputWireX, inputWireY, inputWireZ,
            repeaterX, repeaterY, repeaterZ,
            outputWireX, outputWireY, outputWireZ,
            acceptX, acceptY, acceptZ,
            minRequiredLogicalTicks,
            traceJsonlOut, reportJsonOut
        );

        final ReadinessHandshake hs = queryReadinessOnOwnerThread(
            runId, caseId, caseGeneration, worldName, session.fixtureChunkX, session.fixtureChunkZ
        );
        session.initialRegionId = hs.primaryChunkProof().regionId();
        session.readinessConfirmed = hs.ready();
        if (!hs.ready()) {
            session.observerFailureReason = "Readiness handshake failed: " + hs.reason();
            finalizeSession(session);
            return true;
        }

        sessionsByKey.put(key, session);
        return true;
    }

    @Override
    public boolean acknowledgeStartTriggerOnOwnerThread(
        final String runId,
        final String caseId,
        final long caseGeneration
    ) {
        final ActiveSession session = sessionsByKey.get(runId + "::" + caseId);
        if (session == null || session.completed) {
            return false;
        }
        if (caseGeneration != session.caseGeneration) {
            session.staleAckRejected = true;
            return false;
        }
        if (session.triggerConfirmed) {
            session.duplicateTriggerRejected = true;
            return false;
        }

        final ReadinessHandshake recheck = queryReadinessOnOwnerThread(
            runId, caseId, caseGeneration, session.worldName, session.fixtureChunkX, session.fixtureChunkZ
        );
        if (!recheck.ready()) {
            session.tickReadinessLostDetected = true;
            session.observerFailureReason = "Pre-trigger readiness recheck failed: " + recheck.reason();
            finalizeSession(session);
            return false;
        }
        if (recheck.primaryChunkProof().regionId() != session.initialRegionId) {
            session.topologyDiscontinuityDetected = true;
            session.observerFailureReason = "Region changed before trigger: " + session.initialRegionId
                + " -> " + recheck.primaryChunkProof().regionId();
            finalizeSession(session);
            return false;
        }

        final World world = Bukkit.getWorld(session.worldName);
        if (world == null) {
            session.observerFailureReason = "World missing at trigger ack";
            finalizeSession(session);
            return false;
        }
        final ServerLevel serverLevel = ((CraftWorld) world).getHandle();
        final BlockEntity startBe = serverLevel.getBlockEntity(new BlockPos(session.startX, session.startY, session.startZ));
        if (!(startBe instanceof TestBlockEntity startTestBe)
            || startTestBe.getMode() != TestBlockMode.START
            || !startTestBe.isPowered()) {
            session.observerFailureReason = "START TestBlockEntity missing, wrong mode, or NOT powered at trigger ack";
            finalizeSession(session);
            return false;
        }
        final BlockEntity acceptBeAtStart = serverLevel.getBlockEntity(new BlockPos(session.acceptX, session.acceptY, session.acceptZ));
        if (!(acceptBeAtStart instanceof TestBlockEntity acceptTestBeAtStart)
            || acceptTestBeAtStart.getMode() != TestBlockMode.ACCEPT) {
            session.observerFailureReason = "Observed ACCEPT TestBlockEntity missing or wrong mode at ["
                + session.acceptX + "," + session.acceptY + "," + session.acceptZ + "] at trigger ack";
            finalizeSession(session);
            return false;
        }

        final long tickNow = recheck.primaryChunkProof().localLogicalTick();
        final long redstoneNow = recheck.primaryChunkProof().redstoneGameTime();

        // Also read-only verify input wire power immediately after START pulse
        final Block inputBlock = world.getBlockAt(session.inputWireX, session.inputWireY, session.inputWireZ);
        final BlockData inputData = inputBlock.getBlockData();
        int inputPower = 0;
        if (inputData instanceof AnaloguePowerable ap) {
            inputPower = ap.getPower();
            if (inputPower > 0) {
                session.inputSignalObserved = true;
            }
        }

        session.triggerConfirmed = true;
        session.triggerLogicalTickT0 = tickNow;
        session.triggerRedstoneTimeT0 = redstoneNow;
        session.lastObservedLogicalTick = tickNow;
        appendEvent(session, Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START, tickNow, redstoneNow,
            recheck.primaryChunkProof().regionId(),
            session.startX, session.startY, session.startZ,
            "minecraft:test_block[mode=start]", 0, 15,
            "START confirmed powered; inputWirePower=" + inputPower);
        return true;
    }

    @Override
    public boolean isSessionCompleted(final String runId, final String caseId) {
        return completedReports.containsKey(runId + "::" + caseId);
    }

    @Override
    public ObservationWindowReport getCompletedReport(final String runId, final String caseId) {
        return completedReports.get(runId + "::" + caseId);
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void onBlockRedstone(final BlockRedstoneEvent event) {
        final Block block = event.getBlock();
        final World world = block.getWorld();
        final ThreadedRegionizer.ThreadedRegion<TickRegions.TickRegionData, TickRegions.TickRegionSectionData> region =
            TickRegionScheduler.getCurrentRegion();
        final RegionizedWorldData worldData = TickRegionScheduler.getCurrentRegionizedWorldData();
        if (region == null || worldData == null) {
            return;
        }

        for (final ActiveSession session : sessionsByKey.values()) {
            if (session.completed || !session.worldName.equals(world.getName())) {
                continue;
            }
            if (!session.watchesPos(block.getX(), block.getY(), block.getZ())) {
                continue;
            }
            final long currTick = region.getData().getCurrentTick();
            final long currRedstone = worldData.getRedstoneGameTime();
            if (block.getX() == session.inputWireX && block.getY() == session.inputWireY && block.getZ() == session.inputWireZ
                && event.getNewCurrent() > 0) {
                session.inputSignalObserved = true;
            }
            appendEvent(
                session,
                Phase0BProtocol.ObservationPhase.IN_TICK_REDSTONE_EDGE,
                currTick,
                currRedstone,
                region.id,
                block.getX(),
                block.getY(),
                block.getZ(),
                block.getType().getKey().toString(),
                event.getOldCurrent(),
                event.getNewCurrent(),
                "BlockRedstoneEvent"
            );
        }
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void onServerTickStart(final ServerTickStartEvent event) {
        final ThreadedRegionizer.ThreadedRegion<TickRegions.TickRegionData, TickRegions.TickRegionSectionData> region =
            TickRegionScheduler.getCurrentRegion();
        if (region == null) {
            return;
        }
        final RegionizedWorldData worldData = TickRegionScheduler.getCurrentRegionizedWorldData();
        if (worldData == null) {
            return;
        }
        for (final ActiveSession session : sessionsByKey.values()) {
            if (session.completed || !session.triggerConfirmed) {
                continue;
            }
            final World world = Bukkit.getWorld(session.worldName);
            if (world == null) {
                continue;
            }
            final ServerLevel serverLevel = ((CraftWorld) world).getHandle();
            if (!TickThread.isTickThreadFor(serverLevel, session.fixtureChunkX, session.fixtureChunkZ)) {
                continue;
            }
            if (region.id != session.initialRegionId) {
                session.topologyDiscontinuityDetected = true;
                session.observerFailureReason = "Region topology changed at tick start: " + session.initialRegionId + " -> " + region.id;
                finalizeSession(session);
            }
        }
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void onServerTickEnd(final ServerTickEndEvent event) {
        final ThreadedRegionizer.ThreadedRegion<TickRegions.TickRegionData, TickRegions.TickRegionSectionData> region =
            TickRegionScheduler.getCurrentRegion();
        if (region == null) {
            return;
        }
        final RegionizedWorldData worldData = TickRegionScheduler.getCurrentRegionizedWorldData();
        if (worldData == null) {
            return;
        }

        for (final ActiveSession session : sessionsByKey.values()) {
            if (session.completed || !session.triggerConfirmed) {
                continue;
            }
            final World world = Bukkit.getWorld(session.worldName);
            if (world == null) {
                continue;
            }
            final ServerLevel serverLevel = ((CraftWorld) world).getHandle();
            if (!TickThread.isTickThreadFor(serverLevel, session.fixtureChunkX, session.fixtureChunkZ)) {
                continue;
            }

            final long currTick = region.getData().getCurrentTick();
            final long currRedstone = worldData.getRedstoneGameTime();

            if (region.id != session.initialRegionId) {
                session.topologyDiscontinuityDetected = true;
                session.observerFailureReason = "Region topology changed at tick end: " + session.initialRegionId + " -> " + region.id;
                finalizeSession(session);
                continue;
            }

            final long chunkKey = CoordinateUtils.getChunkKey(session.fixtureChunkX, session.fixtureChunkZ);
            if (!serverLevel.isPositionTickingWithEntitiesLoaded(chunkKey)) {
                session.tickReadinessLostDetected = true;
                session.observerFailureReason = "Chunk lost isPositionTickingWithEntitiesLoaded at tick " + currTick;
                finalizeSession(session);
                continue;
            }

            // Read-only inspection AFTER level.tick() has committed scheduled block ticks for THIS tick.
            // STRICT FAIL-CLOSED: if the observed ACCEPT TestBlockEntity is missing or wrong mode, abort immediately!
            final BlockEntity acceptBe = serverLevel.getBlockEntity(new BlockPos(session.acceptX, session.acceptY, session.acceptZ));
            if (!(acceptBe instanceof TestBlockEntity acceptTestBe) || acceptTestBe.getMode() != TestBlockMode.ACCEPT) {
                session.observerFailureReason = "Observed ACCEPT TestBlockEntity missing or wrong mode at ["
                    + session.acceptX + "," + session.acceptY + "," + session.acceptZ + "] on tick " + currTick;
                finalizeSession(session);
                continue;
            }
            final boolean acceptTriggered = acceptTestBe.hasTriggered();

            final Block outBlock = world.getBlockAt(session.outputWireX, session.outputWireY, session.outputWireZ);
            int outPower = 0;
            if (outBlock.getBlockData() instanceof AnaloguePowerable ap) {
                outPower = ap.getPower();
            }

            // Count strictly post-trigger continuous valid logical ticks (T0+1 .. T0+16) and emit an explicit
            // REGION_TICK_END record for EVERY tick so downstream judges recompute the full window from events.
            if (currTick > session.triggerLogicalTickT0) {
                if (currTick != session.lastObservedLogicalTick + 1L) {
                    session.regionStallDetected = true;
                    session.observerFailureReason = "Non-consecutive logical tick progression: last="
                        + session.lastObservedLogicalTick + ", curr=" + currTick;
                    finalizeSession(session);
                    continue;
                }
                session.lastObservedLogicalTick = currTick;
                session.validLogicalTicksObserved++;

                final int prevAcceptSig = session.outputDetected ? 15 : 0;
                boolean firstAcceptThisTick = false;
                if (acceptTriggered && !session.outputDetected) {
                    firstAcceptThisTick = true;
                    session.outputDetected = true;
                    session.outputLogicalTick = currTick;
                    session.outputRedstoneTime = currRedstone;
                    session.outputDelayLogicalTicks = (int) (currTick - session.triggerLogicalTickT0);
                    session.outputDelayRedstoneTicks = (int) (currRedstone - session.triggerRedstoneTimeT0);
                }
                final int currAcceptSig = (acceptTriggered || session.outputDetected) ? 15 : 0;
                final String tickNote;
                if (firstAcceptThisTick) {
                    tickNote = "ACCEPT triggered (tick " + session.validLogicalTicksObserved
                        + "/" + session.minRequiredLogicalTicks
                        + ", outputWirePower=" + outPower
                        + ", redstoneDelay=" + session.outputDelayRedstoneTicks
                        + ", logicalDelay=" + session.outputDelayLogicalTicks + ")";
                } else if (session.validLogicalTicksObserved >= session.minRequiredLogicalTicks) {
                    tickNote = "Window complete: validLogicalTicksObserved=" + session.validLogicalTicksObserved
                        + " (outputWirePower=" + outPower + ")";
                } else {
                    tickNote = "Tick " + session.validLogicalTicksObserved
                        + "/" + session.minRequiredLogicalTicks
                        + " (outputWirePower=" + outPower + ")";
                }
                appendEvent(
                    session,
                    Phase0BProtocol.ObservationPhase.REGION_TICK_END,
                    currTick,
                    currRedstone,
                    region.id,
                    session.acceptX,
                    session.acceptY,
                    session.acceptZ,
                    "minecraft:test_block[mode=accept]",
                    prevAcceptSig,
                    currAcceptSig,
                    tickNote
                );

                if (session.validLogicalTicksObserved >= session.minRequiredLogicalTicks) {
                    finalizeSession(session);
                }
            } else if (acceptTriggered && !session.outputDetected) {
                // Defensive capture if a 0-tick circuit ever triggered on T0 itself
                session.outputDetected = true;
                session.outputLogicalTick = currTick;
                session.outputRedstoneTime = currRedstone;
                session.outputDelayLogicalTicks = 0;
                session.outputDelayRedstoneTicks = (int) (currRedstone - session.triggerRedstoneTimeT0);
                appendEvent(
                    session,
                    Phase0BProtocol.ObservationPhase.REGION_TICK_END,
                    currTick,
                    currRedstone,
                    region.id,
                    session.acceptX,
                    session.acceptY,
                    session.acceptZ,
                    "minecraft:test_block[mode=accept]",
                    0,
                    15,
                    "ACCEPT triggered at T0 (outputWirePower=" + outPower + ")"
                );
            }
        }
    }

    private void appendEvent(
        final ActiveSession session,
        final Phase0BProtocol.ObservationPhase phase,
        final long localLogicalTick,
        final long redstoneGameTime,
        final long regionId,
        final int x, final int y, final int z,
        final String blockId,
        final int oldSignal,
        final int newSignal,
        final String note
    ) {
        session.events.add(new RedstoneObservationEvent(
            session.runId,
            session.caseId,
            session.caseGeneration,
            session.nextSeq++,
            phase,
            localLogicalTick,
            redstoneGameTime,
            regionId,
            x, y, z,
            blockId,
            oldSignal,
            newSignal,
            note
        ));
    }

    private void finalizeSession(final ActiveSession session) {
        if (session.completed) {
            return;
        }
        session.completed = true;
        final String key = session.runId + "::" + session.caseId;
        sessionsByKey.remove(key);

        final ObservationWindowReport report = new ObservationWindowReport(
            Phase0BProtocol.SCHEMA_VERSION,
            Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED,
            session.runId,
            session.caseId,
            session.caseGeneration,
            session.expectedOutcome,
            session.worldUid,
            session.initialRegionId,
            session.readinessConfirmed,
            session.triggerConfirmed,
            session.inputSignalObserved,
            session.triggerLogicalTickT0,
            session.triggerRedstoneTimeT0,
            session.validLogicalTicksObserved,
            session.minRequiredLogicalTicks,
            session.topologyDiscontinuityDetected,
            session.regionStallDetected,
            session.tickReadinessLostDetected,
            session.duplicateTriggerRejected,
            session.staleAckRejected,
            session.outputDetected,
            session.outputLogicalTick,
            session.outputRedstoneTime,
            session.outputDelayLogicalTicks,
            session.outputDelayRedstoneTicks,
            session.observerFailureReason,
            session.events
        );

        try {
            writeArtifacts(session.traceJsonlOut, session.reportJsonOut, report);
        } catch (final IOException ex) {
            getLogger().severe("[Phase0B-Observer] Failed to write observation artifacts: " + ex.getMessage());
        }
        completedReports.put(key, report);
        getLogger().info("[Phase0B-Observer] Finalized " + key
            + " ready=" + report.readinessConfirmed()
            + " trigger=" + report.triggerConfirmed()
            + " input=" + report.inputSignalObserved()
            + " validTicks=" + report.validLogicalTicksObserved()
            + " output=" + report.outputDetected()
            + " redstoneDelay=" + report.outputDelayRedstoneTicks()
            + " logicalDelay=" + report.outputDelayLogicalTicks()
            + " failure=" + report.observerFailureReason());
    }

    private static String esc(final String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
    }

    private static String eventJson(final RedstoneObservationEvent e) {
        return "{\"run_id\":\"" + esc(e.runId())
            + "\",\"case_id\":\"" + esc(e.caseId())
            + "\",\"case_generation\":" + e.caseGeneration()
            + ",\"seq\":" + e.seq()
            + ",\"phase\":\"" + e.phase().name()
            + "\",\"local_logical_tick\":" + e.localLogicalTick()
            + ",\"redstone_game_time\":" + e.redstoneGameTime()
            + ",\"region_id\":" + e.regionId()
            + ",\"pos\":[" + e.x() + "," + e.y() + "," + e.z() + "]"
            + ",\"block_id\":\"" + esc(e.blockId())
            + "\",\"old_signal\":" + e.oldSignal()
            + ",\"new_signal\":" + e.newSignal()
            + ",\"note\":\"" + esc(e.note()) + "\"}";
    }

    private static void writeArtifacts(
        final Path traceJsonlOut,
        final Path reportJsonOut,
        final ObservationWindowReport r
    ) throws IOException {
        if (traceJsonlOut.getParent() != null) {
            Files.createDirectories(traceJsonlOut.getParent());
        }
        final StringBuilder jsonl = new StringBuilder();
        for (final RedstoneObservationEvent e : r.events()) {
            jsonl.append(eventJson(e)).append('\n');
        }
        Files.writeString(traceJsonlOut, jsonl.toString(), StandardCharsets.UTF_8);

        final StringBuilder rep = new StringBuilder();
        rep.append("{\n");
        rep.append("  \"schema_version\": \"").append(esc(r.schemaVersion())).append("\",\n");
        rep.append("  \"mode\": \"").append(esc(r.mode())).append("\",\n");
        rep.append("  \"run_id\": \"").append(esc(r.runId())).append("\",\n");
        rep.append("  \"case_id\": \"").append(esc(r.caseId())).append("\",\n");
        rep.append("  \"case_generation\": ").append(r.caseGeneration()).append(",\n");
        rep.append("  \"expected_outcome\": \"").append(esc(r.expectedOutcome())).append("\",\n");
        rep.append("  \"world_uid\": \"").append(esc(r.worldUid())).append("\",\n");
        rep.append("  \"initial_region_id\": ").append(r.initialRegionId()).append(",\n");
        rep.append("  \"readiness_confirmed\": ").append(r.readinessConfirmed()).append(",\n");
        rep.append("  \"trigger_confirmed\": ").append(r.triggerConfirmed()).append(",\n");
        rep.append("  \"input_signal_observed\": ").append(r.inputSignalObserved()).append(",\n");
        rep.append("  \"trigger_logical_tick_t0\": ").append(r.triggerLogicalTickT0()).append(",\n");
        rep.append("  \"trigger_redstone_time_t0\": ").append(r.triggerRedstoneTimeT0()).append(",\n");
        rep.append("  \"valid_logical_ticks_observed\": ").append(r.validLogicalTicksObserved()).append(",\n");
        rep.append("  \"min_required_logical_ticks\": ").append(r.minRequiredLogicalTicks()).append(",\n");
        rep.append("  \"topology_discontinuity_detected\": ").append(r.topologyDiscontinuityDetected()).append(",\n");
        rep.append("  \"region_stall_detected\": ").append(r.regionStallDetected()).append(",\n");
        rep.append("  \"tick_readiness_lost_detected\": ").append(r.tickReadinessLostDetected()).append(",\n");
        rep.append("  \"duplicate_trigger_rejected\": ").append(r.duplicateTriggerRejected()).append(",\n");
        rep.append("  \"stale_ack_rejected\": ").append(r.staleAckRejected()).append(",\n");
        rep.append("  \"output_detected\": ").append(r.outputDetected()).append(",\n");
        rep.append("  \"output_logical_tick\": ").append(r.outputLogicalTick()).append(",\n");
        rep.append("  \"output_redstone_time\": ").append(r.outputRedstoneTime()).append(",\n");
        rep.append("  \"output_delay_logical_ticks\": ").append(r.outputDelayLogicalTicks()).append(",\n");
        rep.append("  \"output_delay_redstone_ticks\": ").append(r.outputDelayRedstoneTicks()).append(",\n");
        rep.append("  \"observer_failure_reason\": \"").append(esc(r.observerFailureReason())).append("\",\n");
        rep.append("  \"events\": [\n");
        for (int i = 0; i < r.events().size(); i++) {
            rep.append("    ").append(eventJson(r.events().get(i)));
            if (i + 1 < r.events().size()) {
                rep.append(",");
            }
            rep.append("\n");
        }
        rep.append("  ]\n");
        rep.append("}\n");
        Files.writeString(reportJsonOut, rep.toString(), StandardCharsets.UTF_8);
    }
}

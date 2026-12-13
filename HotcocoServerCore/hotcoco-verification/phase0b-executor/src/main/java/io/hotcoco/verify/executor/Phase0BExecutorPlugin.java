// SPDX-License-Identifier: GPL-3.0-or-later
package io.hotcoco.verify.executor;

import com.mojang.brigadier.tree.RootCommandNode;
import io.hotcoco.spi.ObservationWindowReport;
import io.hotcoco.spi.Phase0BProtocol;
import io.hotcoco.spi.ReadOnlyObserverPort;
import io.hotcoco.spi.ReadinessHandshake;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.RepeaterBlock;
import net.minecraft.world.level.block.TestBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.TestBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.TestBlockMode;
import org.bukkit.Bukkit;
import org.bukkit.World;
import org.bukkit.craftbukkit.CraftWorld;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.server.ServerLoadEvent;
import org.bukkit.plugin.java.JavaPlugin;

/**
 * Phase 0B Separate Test Fixture Executor Plugin (test-only; physically decoupled from Observer).
 *
 * Enforced by L1 bytecode rule R4_executor_observer_decoupled:
 * Imports ZERO classes from io.hotcoco.verify.observer.*; communicates solely via Layer 1
 * io.hotcoco.spi.ReadOnlyObserverPort obtained from Bukkit ServicesManager.
 */
public final class Phase0BExecutorPlugin extends JavaPlugin implements Listener {

    private static final List<String> FOLIA_EXPECTED_DISABLED_COMMANDS = List.of(
        "test", "tick", "datapack", "debug", "function", "loot",
        "reload", "return", "schedule", "scoreboard", "spectate",
        "spreadplayers", "tag", "team", "teammsg", "trigger", "perf", "save-all"
    );

    /**
     * Executor-side single-shot trigger gate: blocks duplicate and stale-generation triggers
     * BEFORE any Minecraft world side effect (TestBlockEntity.trigger()) executes.
     */
    private static final class SingleShotTriggerGate {
        private final long expectedGeneration;
        private final AtomicBoolean fired = new AtomicBoolean(false);
        private final AtomicInteger realInvocations = new AtomicInteger(0);

        SingleShotTriggerGate(final long expectedGeneration) {
            this.expectedGeneration = expectedGeneration;
        }

        boolean tryTriggerOnce(final long generation, final Runnable worldSideEffect) {
            if (generation != this.expectedGeneration) {
                return false;
            }
            if (!this.fired.compareAndSet(false, true)) {
                return false;
            }
            this.realInvocations.incrementAndGet();
            worldSideEffect.run();
            return true;
        }

        int realInvocationCount() {
            return this.realInvocations.get();
        }
    }

    private ReadOnlyObserverPort observerPort;

    @Override
    public void onEnable() {
        this.observerPort = Bukkit.getServicesManager().load(ReadOnlyObserverPort.class);
        if (this.observerPort == null) {
            getLogger().severe("[Phase0B-Executor] ReadOnlyObserverPort SPI not found! Disabling.");
            Bukkit.shutdown();
            return;
        }
        Bukkit.getPluginManager().registerEvents(this, this);
        getLogger().info("[Phase0B-Executor] Enabled separate fixture executor (SPI bound cleanly)");
    }

    @EventHandler
    public void onServerLoad(final ServerLoadEvent event) {
        final String cfgPathStr = System.getProperty("hotcoco.phase0b.config", "");
        if (cfgPathStr.isBlank()) {
            getLogger().warning("[Phase0B-Executor] -Dhotcoco.phase0b.config not set; idle.");
            return;
        }
        final Properties props = new Properties();
        try (InputStream in = Files.newInputStream(Path.of(cfgPathStr))) {
            props.load(in);
        } catch (final IOException ex) {
            getLogger().severe("[Phase0B-Executor] Failed to read config: " + ex.getMessage());
            Bukkit.shutdown();
            return;
        }

        final String runId = props.getProperty("run_id", "phase0b-run");
        final String caseId = props.getProperty("case_id", "repeater_signal");
        final long caseGen = Long.parseLong(props.getProperty("case_generation", "1"));
        final String scenario = props.getProperty("scenario", "POSITIVE_REPEATER");
        final int minTicks = Integer.parseInt(props.getProperty("min_logical_ticks", "16"));
        final Path outDir = Path.of(props.getProperty("output_dir", "."));
        final boolean auditCommands = Boolean.parseBoolean(props.getProperty("audit_disabled_commands", "false"));

        if (auditCommands) {
            writeDisabledCommandsAudit(outDir.resolve("disabled-commands-audit.json"));
        }

        final World world = Bukkit.getWorld("world");
        if (world == null) {
            getLogger().severe("[Phase0B-Executor] Overworld 'world' not found!");
            Bukkit.shutdown();
            return;
        }

        if ("INFRA_UNREADY_CHUNK".equals(scenario)) {
            runUnreadyChunkControl(world, runId, caseId, caseGen, minTicks, outDir);
            return;
        }

        final boolean placeRepeater = "POSITIVE_REPEATER".equals(scenario);
        final boolean removeAcceptMidWindow = "INFRA_MISSING_ACCEPT".equals(scenario);
        final String expectedOutcome = placeRepeater ? "POSITIVE_SIGNAL_PASS" : "NEGATIVE_BROKEN_REJECT";

        // Fixed single-region coordinates inside chunk (2, 2) (well inside grid cell (0,0) for grid-exponent=4)
        final int cx = 2;
        final int cz = 2;
        final int baseX = 32;
        final int baseY = 100;
        final int baseZ = 32;

        // Add plugin chunk ticket so target chunk & 3x3 neighborhood reach real TICKING / ENTITY_TICKING state
        world.addPluginChunkTicket(cx, cz, this);
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                if (dx != 0 || dz != 0) {
                    world.addPluginChunkTicket(cx + dx, cz + dz, this);
                }
            }
        }

        final AtomicInteger waitAttempts = new AtomicInteger(0);
        Bukkit.getRegionScheduler().runAtFixedRate(this, world, cx, cz, task -> {
            final int attempt = waitAttempts.incrementAndGet();
            final ReadinessHandshake hs = observerPort.queryReadinessOnOwnerThread(runId, caseId, caseGen, world.getName(), cx, cz);
            if (!hs.ready()) {
                if (attempt >= 80) {
                    task.cancel();
                    getLogger().severe("[Phase0B-Executor] Readiness timeout: " + hs.reason());
                    writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                        false, false, false, false, 0, false, false, "Readiness handshake timeout: " + hs.reason());
                    cleanupTicketsAndShutdown(world);
                }
                return;
            }
            task.cancel();
            getLogger().info("[Phase0B-Executor] Readiness handshake READY on attempt " + attempt
                + " (regionId=" + hs.primaryChunkProof().regionId()
                + ", tick=" + hs.primaryChunkProof().localLogicalTick() + ")");

            // Prepare exact Vanilla-mirrored circuit + input LOG branch on solid stone floor
            placeCircuitFixture(world, baseX, baseY, baseZ, placeRepeater);

            // Wait 2 setup logical ticks (matching Vanilla setup_ticks: 2) before opening observation & firing START
            Bukkit.getRegionScheduler().runDelayed(this, world, cx, cz, delayedTask -> {
                final ReadinessHandshake preTrigger = observerPort.queryReadinessOnOwnerThread(runId, caseId, caseGen, world.getName(), cx, cz);
                if (!preTrigger.ready()) {
                    writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                        false, false, false, false, 0, false, false, "Pre-trigger recheck failed: " + preTrigger.reason());
                    cleanupTicketsAndShutdown(world);
                    return;
                }

                final Path traceOut = outDir.resolve("observer-trace.jsonl");
                final Path reportOut = outDir.resolve("observer-report.json");
                final boolean opened = observerPort.beginReadOnlyObservation(
                    runId, caseId, caseGen, expectedOutcome, world.getName(),
                    baseX, baseY, baseZ,
                    baseX + 1, baseY, baseZ,
                    baseX + 2, baseY, baseZ,
                    baseX + 3, baseY, baseZ,
                    baseX + 4, baseY, baseZ,
                    minTicks, traceOut, reportOut
                );
                if (!opened) {
                    writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                        false, false, false, false, 0, false, false, "Observer rejected session open");
                    cleanupTicketsAndShutdown(world);
                    return;
                }

                final ServerLevel serverLevel = ((CraftWorld) world).getHandle();
                final BlockEntity startBe = serverLevel.getBlockEntity(new BlockPos(baseX, baseY, baseZ));
                if (!(startBe instanceof TestBlockEntity startTestBe)) {
                    writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                        false, false, false, false, 0, false, false, "START TestBlockEntity missing after fixture placement");
                    cleanupTicketsAndShutdown(world);
                    return;
                }

                // Single-shot gate: execute real START trigger ONCE, then prove duplicate & stale triggers
                // are blocked BEFORE executing any world side effect (realTriggerInvocations stays 1).
                final SingleShotTriggerGate triggerGate = new SingleShotTriggerGate(caseGen);
                final boolean firstTriggered = triggerGate.tryTriggerOnce(caseGen, startTestBe::trigger);
                final boolean secondTriggerBlocked = !triggerGate.tryTriggerOnce(caseGen, startTestBe::trigger);
                final boolean staleGenTriggerBlocked = !triggerGate.tryTriggerOnce(caseGen - 1L, startTestBe::trigger);
                final int realInvocations = triggerGate.realInvocationCount();

                final boolean ackAccepted = firstTriggered
                    && observerPort.acknowledgeStartTriggerOnOwnerThread(runId, caseId, caseGen);
                // Live proof that duplicate & stale-generation observer ACKs are also rejected
                final boolean dupAckRejected = !observerPort.acknowledgeStartTriggerOnOwnerThread(runId, caseId, caseGen);
                final boolean staleAckRejected = !observerPort.acknowledgeStartTriggerOnOwnerThread(runId, caseId, caseGen - 1L);

                if (removeAcceptMidWindow) {
                    // Live Phase 0B-R2 control: remove observed ACCEPT target at T0+2 to prove observer immediately
                    // aborts with INFRASTRUCTURE_FAILURE instead of logging fake zero-signal ACCEPT ticks.
                    Bukkit.getRegionScheduler().runDelayed(this, world, cx, cz, breakTask -> {
                        serverLevel.setBlock(new BlockPos(baseX + 4, baseY, baseZ), Blocks.AIR.defaultBlockState(), Block.UPDATE_ALL);
                    }, 2L);
                }

                // Poll until observer finishes full >= 16 valid logical ticks window (or aborts on infra failure)
                final AtomicInteger watchTicks = new AtomicInteger(0);
                Bukkit.getRegionScheduler().runAtFixedRate(this, world, cx, cz, waitDone -> {
                    final int wt = watchTicks.incrementAndGet();
                    if (observerPort.isSessionCompleted(runId, caseId)) {
                        waitDone.cancel();
                        final ObservationWindowReport rep = observerPort.getCompletedReport(runId, caseId);
                        writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                            true, ackAccepted, dupAckRejected, staleAckRejected,
                            realInvocations, secondTriggerBlocked, staleGenTriggerBlocked,
                            rep != null ? "COMPLETED validTicks=" + rep.validLogicalTicksObserved() : "NULL_REPORT");
                        cleanupTicketsAndShutdown(world);
                    } else if (wt >= 120) {
                        waitDone.cancel();
                        writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, scenario,
                            true, ackAccepted, dupAckRejected, staleAckRejected,
                            realInvocations, secondTriggerBlocked, staleGenTriggerBlocked,
                            "TIMEOUT_WAITING_FOR_OBSERVER_WINDOW");
                        cleanupTicketsAndShutdown(world);
                    }
                }, 1L, 1L);
            }, 2L);
        }, 2L, 2L);
    }

    /**
     * Live infrastructure-failure control: targets faraway un-ticketed chunk (64, 64) WITHOUT adding
     * chunk tickets and verifies the observer fails readiness handshake cleanly (never false negative pass!).
     */
    private void runUnreadyChunkControl(
        final World world,
        final String runId,
        final String caseId,
        final long caseGen,
        final int minTicks,
        final Path outDir
    ) {
        final int farCx = 64;
        final int farCz = 64;
        final int fx = farCx << 4;
        final int fz = farCz << 4;
        // Intentionally run from global scheduler off-region and WITHOUT tickets so readiness MUST fail
        Bukkit.getGlobalRegionScheduler().runDelayed(this, task -> {
            final ReadinessHandshake hs = observerPort.queryReadinessOnOwnerThread(runId, caseId, caseGen, world.getName(), farCx, farCz);
            final Path traceOut = outDir.resolve("observer-trace.jsonl");
            final Path reportOut = outDir.resolve("observer-report.json");
            observerPort.beginReadOnlyObservation(
                runId, caseId, caseGen, "NEGATIVE_BROKEN_REJECT", world.getName(),
                fx, 100, fz,
                fx + 1, 100, fz,
                fx + 2, 100, fz,
                fx + 3, 100, fz,
                fx + 4, 100, fz,
                minTicks, traceOut, reportOut
            );
            writeExecutorReceipt(outDir.resolve("executor-receipt.json"), runId, caseId, caseGen, "INFRA_UNREADY_CHUNK",
                hs.ready(), false, false, false, 0, false, false, "Intentional unready chunk handshake: " + hs.reason());
            Bukkit.shutdown();
        }, 5L);
    }

    private void placeCircuitFixture(
        final World world,
        final int baseX,
        final int baseY,
        final int baseZ,
        final boolean placeRepeater
    ) {
        final ServerLevel level = ((CraftWorld) world).getHandle();
        // Clear 7x4x6 volume around fixture and place solid stone floor at baseY - 1
        for (int dx = -1; dx <= 5; dx++) {
            for (int dz = -2; dz <= 3; dz++) {
                level.setBlock(new BlockPos(baseX + dx, baseY - 1, baseZ + dz), Blocks.STONE.defaultBlockState(), Block.UPDATE_ALL);
                for (int dy = 0; dy <= 2; dy++) {
                    level.setBlock(new BlockPos(baseX + dx, baseY + dy, baseZ + dz), Blocks.AIR.defaultBlockState(), Block.UPDATE_ALL);
                }
            }
        }
        // (0,0): START test_block
        final BlockPos startPos = new BlockPos(baseX, baseY, baseZ);
        final BlockState startState = Blocks.TEST_BLOCK.defaultBlockState().setValue(TestBlock.MODE, TestBlockMode.START);
        level.setBlock(startPos, startState, Block.UPDATE_ALL);
        if (level.getBlockEntity(startPos) instanceof TestBlockEntity startBe) {
            startBe.setMessage("HOTCOCO_START_TRIGGERED");
        }
        // (1,0): input redstone_wire
        level.setBlock(new BlockPos(baseX + 1, baseY, baseZ), Blocks.REDSTONE_WIRE.defaultBlockState(), Block.UPDATE_ALL);
        // (1,1) -> (1,2): Vanilla-mirrored input-activation LOG branch (only reachable through input wire at (1,0))
        level.setBlock(new BlockPos(baseX + 1, baseY, baseZ + 1), Blocks.REDSTONE_WIRE.defaultBlockState(), Block.UPDATE_ALL);
        final BlockPos logPos = new BlockPos(baseX + 1, baseY, baseZ + 2);
        final BlockState logState = Blocks.TEST_BLOCK.defaultBlockState().setValue(TestBlock.MODE, TestBlockMode.LOG);
        level.setBlock(logPos, logState, Block.UPDATE_ALL);
        if (level.getBlockEntity(logPos) instanceof TestBlockEntity logBe) {
            logBe.setMessage("HOTCOCO_INPUT_WIRE_ACTIVATED");
        }
        // (2,0): repeater[facing=west,delay=1] (positive) OR air (negative)
        if (placeRepeater) {
            final BlockState repState = Blocks.REPEATER.defaultBlockState()
                .setValue(RepeaterBlock.FACING, Direction.WEST)
                .setValue(RepeaterBlock.DELAY, 1);
            level.setBlock(new BlockPos(baseX + 2, baseY, baseZ), repState, Block.UPDATE_ALL);
        } else {
            level.setBlock(new BlockPos(baseX + 2, baseY, baseZ), Blocks.AIR.defaultBlockState(), Block.UPDATE_ALL);
        }
        // (3,0): output redstone_wire
        level.setBlock(new BlockPos(baseX + 3, baseY, baseZ), Blocks.REDSTONE_WIRE.defaultBlockState(), Block.UPDATE_ALL);
        // (4,0): ACCEPT test_block
        final BlockState acceptState = Blocks.TEST_BLOCK.defaultBlockState().setValue(TestBlock.MODE, TestBlockMode.ACCEPT);
        level.setBlock(new BlockPos(baseX + 4, baseY, baseZ), acceptState, Block.UPDATE_ALL);
    }

    private void writeDisabledCommandsAudit(final Path outFile) {
        final RootCommandNode<CommandSourceStack> root = MinecraftServer.getServer().getCommands().getDispatcher().getRoot();
        final Map<String, Boolean> presence = new LinkedHashMap<>();
        int absentCount = 0;
        for (final String cmd : FOLIA_EXPECTED_DISABLED_COMMANDS) {
            final boolean present = root.getChild(cmd) != null;
            presence.put(cmd, present);
            if (!present) {
                absentCount++;
            }
        }
        final StringBuilder sb = new StringBuilder();
        sb.append("{\n");
        sb.append("  \"checked_commands_count\": ").append(FOLIA_EXPECTED_DISABLED_COMMANDS.size()).append(",\n");
        sb.append("  \"disabled_absent_count\": ").append(absentCount).append(",\n");
        sb.append("  \"all_expected_folia_disabled_commands_absent\": ").append(absentCount == FOLIA_EXPECTED_DISABLED_COMMANDS.size()).append(",\n");
        sb.append("  \"command_registered_in_root\": {\n");
        int idx = 0;
        for (final Map.Entry<String, Boolean> e : presence.entrySet()) {
            sb.append("    \"").append(e.getKey()).append("\": ").append(e.getValue());
            if (++idx < presence.size()) sb.append(",");
            sb.append("\n");
        }
        sb.append("  }\n");
        sb.append("}\n");
        try {
            if (outFile.getParent() != null) Files.createDirectories(outFile.getParent());
            Files.writeString(outFile, sb.toString(), StandardCharsets.UTF_8);
        } catch (final IOException ex) {
            getLogger().severe("[Phase0B-Executor] Failed writing disabled-commands-audit.json: " + ex.getMessage());
        }
    }

    private void writeExecutorReceipt(
        final Path outFile,
        final String runId,
        final String caseId,
        final long caseGen,
        final String scenario,
        final boolean readinessConfirmed,
        final boolean triggerAckAccepted,
        final boolean duplicateTriggerRejected,
        final boolean staleAckRejected,
        final int realTriggerInvocations,
        final boolean secondTriggerBlockedBeforeSideEffect,
        final boolean staleGenTriggerBlockedBeforeSideEffect,
        final String note
    ) {
        final String json = "{\n"
            + "  \"run_id\": \"" + esc(runId) + "\",\n"
            + "  \"case_id\": \"" + esc(caseId) + "\",\n"
            + "  \"case_generation\": " + caseGen + ",\n"
            + "  \"scenario\": \"" + esc(scenario) + "\",\n"
            + "  \"readiness_confirmed\": " + readinessConfirmed + ",\n"
            + "  \"trigger_ack_accepted\": " + triggerAckAccepted + ",\n"
            + "  \"duplicate_trigger_rejected\": " + duplicateTriggerRejected + ",\n"
            + "  \"stale_ack_rejected\": " + staleAckRejected + ",\n"
            + "  \"real_trigger_invocations\": " + realTriggerInvocations + ",\n"
            + "  \"second_trigger_blocked_before_side_effect\": " + secondTriggerBlockedBeforeSideEffect + ",\n"
            + "  \"stale_gen_trigger_blocked_before_side_effect\": " + staleGenTriggerBlockedBeforeSideEffect + ",\n"
            + "  \"note\": \"" + esc(note) + "\"\n"
            + "}\n";
        try {
            if (outFile.getParent() != null) Files.createDirectories(outFile.getParent());
            Files.writeString(outFile, json, StandardCharsets.UTF_8);
        } catch (final IOException ex) {
            getLogger().severe("[Phase0B-Executor] Failed writing executor-receipt.json: " + ex.getMessage());
        }
    }

    private void cleanupTicketsAndShutdown(final World world) {
        world.removePluginChunkTickets(this);
        Bukkit.getGlobalRegionScheduler().runDelayed(this, t -> Bukkit.shutdown(), 2L);
    }

    private static String esc(final String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
    }
}

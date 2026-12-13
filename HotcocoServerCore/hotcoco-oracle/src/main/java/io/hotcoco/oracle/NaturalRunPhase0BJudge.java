// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import io.hotcoco.spi.ObservationWindowReport;
import io.hotcoco.spi.Phase0BProtocol;
import io.hotcoco.spi.RedstoneObservationEvent;
import java.util.HashSet;
import java.util.Set;

/**
 * Strict fail-closed judge for Phase 0B minimal natural-run observation reports (Phase 0B-R1 hardened).
 *
 * NEVER trusts summary fields blindly: recomputes trigger T0, input wire activation, continuous 16-tick
 * post-trigger REGION_TICK_END progression, region ID invariance across ALL events, and ACCEPT output
 * state/timing directly from the immutable event log and cross-checks summary consistency.
 */
public final class NaturalRunPhase0BJudge {

    private final Set<String> seenRunCaseKeys = new HashSet<>();

    public OracleVerdict.Decision judge(final ObservationWindowReport report) {
        if (report == null) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Missing observation report (null)"
            );
        }
        if (!Phase0BProtocol.SCHEMA_VERSION.equals(report.schemaVersion())) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Unexpected schemaVersion: " + report.schemaVersion()
            );
        }
        if (!Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED.equals(report.mode())) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Invalid observation mode (must be NATURAL_RUN_OBSERVED): " + report.mode()
            );
        }
        if (report.runId().isBlank() || report.caseId().isBlank()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Blank runId or caseId"
            );
        }
        final String key = report.runId() + "::" + report.caseId();
        if (!seenRunCaseKeys.add(key)) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Duplicate runId+caseId detected: " + key
            );
        }
        if (!report.observerFailureReason().isBlank()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Observer reported infrastructure failure: " + report.observerFailureReason()
            );
        }
        if (!report.readinessConfirmed()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Deterministic readiness handshake was NOT confirmed (chunk/region not tick-ready)"
            );
        }
        if (report.topologyDiscontinuityDetected()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Region topology discontinuity detected during observation window"
            );
        }
        if (report.regionStallDetected()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Region tick stall detected during observation window"
            );
        }
        if (report.tickReadinessLostDetected()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Chunk real tick readiness lost during observation window"
            );
        }
        if (!report.triggerConfirmed() || !report.inputSignalObserved()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Input START trigger or downstream input wire activation was NOT proven"
            );
        }

        // Recompute EVERY invariant directly from the immutable event sequence
        long expectedSeq = 1L;
        int startCount = 0;
        long recomputedT0 = -1L;
        long recomputedR0 = -1L;
        int startX = 0;
        int startY = 0;
        int startZ = 0;
        boolean recomputedInputWireActivated = false;
        long inputWireTick = -1L;
        int inputWireX = Integer.MIN_VALUE;
        int inputWireY = Integer.MIN_VALUE;
        int inputWireZ = Integer.MIN_VALUE;
        long lastTickEndTick = -1L;
        int recomputedValidTicks = 0;
        boolean recomputedAcceptTriggered = false;
        boolean recomputedOutputWireLit = false;
        long recomputedOutTick = -1L;
        long recomputedOutRedstone = -1L;

        for (final RedstoneObservationEvent ev : report.events()) {
            if (!report.runId().equals(ev.runId()) || !report.caseId().equals(ev.caseId())) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Event runId/caseId mismatch at seq=" + ev.seq()
                );
            }
            if (ev.caseGeneration() != report.caseGeneration()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Stale or cross-generation event detected: eventGen=" + ev.caseGeneration()
                        + " != reportGen=" + report.caseGeneration()
                );
            }
            if (ev.regionId() != report.initialRegionId()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Region topology changed in event seq=" + ev.seq() + ": eventRegion=" + ev.regionId()
                        + " != initialRegionId=" + report.initialRegionId()
                );
            }
            if (ev.seq() != expectedSeq) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Non-monotonic or duplicate event sequence: expected " + expectedSeq + ", got " + ev.seq()
                );
            }
            if (ev.oldSignal() < 0 || ev.oldSignal() > 15 || ev.newSignal() < 0 || ev.newSignal() > 15) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Out-of-range redstone signal at seq=" + ev.seq() + ": old=" + ev.oldSignal() + ", new=" + ev.newSignal()
                );
            }
            expectedSeq++;

            if (ev.phase() == Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START) {
                startCount++;
                recomputedT0 = ev.localLogicalTick();
                recomputedR0 = ev.redstoneGameTime();
                startX = ev.x();
                startY = ev.y();
                startZ = ev.z();
            } else if (ev.phase() == Phase0BProtocol.ObservationPhase.IN_TICK_REDSTONE_EDGE) {
                if ("minecraft:redstone_wire".equals(ev.blockId()) && ev.newSignal() > 0) {
                    if (startCount == 0 && !recomputedInputWireActivated) {
                        recomputedInputWireActivated = true;
                        inputWireTick = ev.localLogicalTick();
                        inputWireX = ev.x();
                        inputWireY = ev.y();
                        inputWireZ = ev.z();
                    } else if (startCount == 1
                        && ev.x() == startX + 3 && ev.y() == startY && ev.z() == startZ) {
                        recomputedOutputWireLit = true;
                    }
                }
            } else if (ev.phase() == Phase0BProtocol.ObservationPhase.REGION_TICK_END) {
                if (startCount != 1) {
                    return new OracleVerdict.Decision(
                        OracleVerdict.INFRASTRUCTURE_FAILURE,
                        "REGION_TICK_END observed before single EXECUTOR_TRIGGER_START at seq=" + ev.seq()
                    );
                }
                if (!"minecraft:test_block[mode=accept]".equals(ev.blockId())) {
                    return new OracleVerdict.Decision(
                        OracleVerdict.INFRASTRUCTURE_FAILURE,
                        "REGION_TICK_END at seq=" + ev.seq() + " observed unexpected blockId=" + ev.blockId()
                            + " (expected minecraft:test_block[mode=accept])"
                    );
                }
                if (ev.x() != startX + 4 || ev.y() != startY || ev.z() != startZ) {
                    return new OracleVerdict.Decision(
                        OracleVerdict.INFRASTRUCTURE_FAILURE,
                        "REGION_TICK_END at seq=" + ev.seq() + " observed wrong ACCEPT pos ["
                            + ev.x() + "," + ev.y() + "," + ev.z() + "] (expected ["
                            + (startX + 4) + "," + startY + "," + startZ + "])"
                    );
                }
                if (ev.localLogicalTick() > recomputedT0) {
                    final long expectedTick = (lastTickEndTick == -1L) ? (recomputedT0 + 1L) : (lastTickEndTick + 1L);
                    if (ev.localLogicalTick() != expectedTick) {
                        return new OracleVerdict.Decision(
                            OracleVerdict.INFRASTRUCTURE_FAILURE,
                            "Non-consecutive REGION_TICK_END sequence: expected tick " + expectedTick
                                + ", got " + ev.localLogicalTick()
                        );
                    }
                    lastTickEndTick = ev.localLogicalTick();
                    recomputedValidTicks++;
                }
                if (ev.newSignal() > 0 || ev.oldSignal() > 0) {
                    if (!recomputedAcceptTriggered) {
                        recomputedAcceptTriggered = true;
                        recomputedOutTick = ev.localLogicalTick();
                        recomputedOutRedstone = ev.redstoneGameTime();
                    }
                }
            }
        }

        if (startCount != 1) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Expected exactly 1 EXECUTOR_TRIGGER_START event, observed " + startCount
            );
        }
        if (recomputedT0 != report.triggerLogicalTickT0() || recomputedR0 != report.triggerRedstoneTimeT0()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Summary T0/R0 contradicts START event"
            );
        }
        if (!recomputedInputWireActivated
            || inputWireTick != recomputedT0
            || inputWireX != startX + 1 || inputWireY != startY || inputWireZ != startZ) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "No IN_TICK_REDSTONE_EDGE event proving input wire activation at [startX+1,startY,startZ] on T0"
            );
        }
        final int requiredTicks = Math.max(Phase0BProtocol.DEFAULT_MIN_VALID_LOGICAL_TICKS, report.minRequiredLogicalTicks());
        if (recomputedValidTicks < requiredTicks || recomputedValidTicks != report.validLogicalTicksObserved()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Incomplete or inconsistent observation window: recomputed " + recomputedValidTicks
                    + " consecutive REGION_TICK_END events vs summary=" + report.validLogicalTicksObserved()
                    + " (required>=" + requiredTicks + ")"
            );
        }
        if (recomputedAcceptTriggered != report.outputDetected()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Summary outputDetected=" + report.outputDetected()
                    + " contradicts ACCEPT events=" + recomputedAcceptTriggered
            );
        }

        if ("POSITIVE_SIGNAL_PASS".equals(report.expectedOutcome())) {
            if (!recomputedAcceptTriggered) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Positive control failed: expected ACCEPT signal within " + requiredTicks + " logical ticks, none observed"
                );
            }
            final int recomputedLogicalDelay = (int) (recomputedOutTick - recomputedT0);
            final int recomputedRedstoneDelay = (int) (recomputedOutRedstone - recomputedR0);
            if (recomputedLogicalDelay != report.outputDelayLogicalTicks()
                || recomputedRedstoneDelay != report.outputDelayRedstoneTicks()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Summary output delays contradict ACCEPT event timestamps"
                );
            }
            if (recomputedLogicalDelay < 0 || recomputedLogicalDelay > requiredTicks
                || recomputedRedstoneDelay < 0 || recomputedRedstoneDelay > requiredTicks) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Positive control output delay out of window: logical=" + recomputedLogicalDelay
                        + ", redstone=" + recomputedRedstoneDelay
                );
            }
            return new OracleVerdict.Decision(
                OracleVerdict.PASS,
                "Positive control passed: output recomputed at +" + recomputedRedstoneDelay
                    + " redstone ticks (+" + recomputedLogicalDelay + " logical ticks) across "
                    + recomputedValidTicks + " consecutive verified ticks"
            );
        }

        if ("NEGATIVE_BROKEN_REJECT".equals(report.expectedOutcome())) {
            if (recomputedAcceptTriggered || recomputedOutputWireLit) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Negative control unexpectedly observed ACCEPT or output wire signal"
                );
            }
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_BROKEN_CIRCUIT_REJECTED,
                "Negative control properly rejected broken circuit: input edge confirmed at T0="
                    + recomputedT0 + ", full " + recomputedValidTicks
                    + " consecutive REGION_TICK_END events verified with zero output"
            );
        }

        return new OracleVerdict.Decision(
            OracleVerdict.INFRASTRUCTURE_FAILURE,
            "Unknown expectedOutcome: " + report.expectedOutcome()
        );
    }
}

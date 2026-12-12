// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import io.hotcoco.spi.ObservationWindowReport;
import io.hotcoco.spi.Phase0BProtocol;
import io.hotcoco.spi.RedstoneObservationEvent;
import java.util.HashSet;
import java.util.Set;

/**
 * Strict fail-closed judge for Phase 0B minimal natural-run observation reports.
 *
 * Enforces docs/05 §2.2 rules:
 * - Never treats unready chunks, missing triggers, <16 valid logical ticks, topology discontinuity,
 *   region stall, duplicate run/case IDs, duplicate triggers, or stale generations as a valid negative rejection:
 *   ALL such conditions MUST be classified as INFRASTRUCTURE_FAILURE.
 * - Explicitly enforces mode == NATURAL_RUN_OBSERVED (never mislabeled as controlled stepping).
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
        final int requiredTicks = Math.max(Phase0BProtocol.DEFAULT_MIN_VALID_LOGICAL_TICKS, report.minRequiredLogicalTicks());
        if (report.validLogicalTicksObserved() < requiredTicks) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Incomplete observation window: observed " + report.validLogicalTicksObserved()
                    + " valid logical ticks < required " + requiredTicks
            );
        }

        // Validate immutable event sequence integrity (monotonic seq, no stale gen, single START)
        long expectedSeq = 1L;
        int startCount = 0;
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
            if (ev.seq() != expectedSeq) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Non-monotonic or duplicate event sequence: expected " + expectedSeq + ", got " + ev.seq()
                );
            }
            expectedSeq++;
            if (ev.phase() == Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START) {
                startCount++;
            }
        }
        if (startCount != 1) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Expected exactly 1 EXECUTOR_TRIGGER_START event, observed " + startCount
            );
        }

        if ("POSITIVE_SIGNAL_PASS".equals(report.expectedOutcome())) {
            if (!report.outputDetected()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Positive control failed: expected output signal within " + requiredTicks + " logical ticks, none observed"
                );
            }
            if (report.outputDelayLogicalTicks() < 0 || report.outputDelayLogicalTicks() > requiredTicks) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Positive control output delay out of window: " + report.outputDelayLogicalTicks()
                );
            }
            return new OracleVerdict.Decision(
                OracleVerdict.PASS,
                "Positive control passed: output observed at +" + report.outputDelayLogicalTicks()
                    + " logical ticks across " + report.validLogicalTicksObserved() + " valid continuous ticks"
            );
        }

        if ("NEGATIVE_BROKEN_REJECT".equals(report.expectedOutcome())) {
            if (report.outputDetected()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Negative control unexpectedly observed output at +" + report.outputDelayLogicalTicks() + " ticks"
                );
            }
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_BROKEN_CIRCUIT_REJECTED,
                "Negative control properly rejected broken circuit: input confirmed at T0="
                    + report.triggerLogicalTickT0() + ", full " + report.validLogicalTicksObserved()
                    + " valid logical ticks observed with zero output"
            );
        }

        return new OracleVerdict.Decision(
            OracleVerdict.INFRASTRUCTURE_FAILURE,
            "Unknown expectedOutcome: " + report.expectedOutcome()
        );
    }
}

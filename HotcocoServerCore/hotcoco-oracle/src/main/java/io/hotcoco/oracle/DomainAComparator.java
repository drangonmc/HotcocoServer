// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;

/**
 * L4 Domain A: Deterministic tick-by-tick trajectory comparator (Phase 0B-R1 hardened).
 * Fails immediately on first discrepancy: missing report, duplicate ID, stale ack/generation,
 * +1 tick timing shift, same-tick subTickOrder mismatch/inversion, or state mismatch.
 */
public final class DomainAComparator {

    public record TraceEntry(
        String eventId,
        long generation,
        long relativeTick,
        int subTickOrder,
        String targetPos,
        String blockId,
        int signalValue
    ) {
        public TraceEntry {
            Objects.requireNonNull(eventId, "eventId");
            Objects.requireNonNull(targetPos, "targetPos");
            Objects.requireNonNull(blockId, "blockId");
        }
    }

    public record TraceReport(
        String runId,
        long expectedGeneration,
        List<TraceEntry> entries
    ) {
        public TraceReport {
            Objects.requireNonNull(runId, "runId");
            entries = List.copyOf(Objects.requireNonNull(entries, "entries"));
        }
    }

    public OracleVerdict.Decision compare(final TraceReport reference, final TraceReport candidate) {
        if (reference == null || candidate == null) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Missing report: reference=" + (reference != null) + ", candidate=" + (candidate != null)
            );
        }
        if (reference.entries().isEmpty() || candidate.entries().isEmpty()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Zero-entry trace report is forbidden"
            );
        }

        final OracleVerdict.Decision refCheck = validateSingle(reference, "reference");
        if (refCheck != null) {
            return refCheck;
        }
        final OracleVerdict.Decision candCheck = validateSingle(candidate, "candidate");
        if (candCheck != null) {
            return candCheck;
        }

        final int minLen = Math.min(reference.entries().size(), candidate.entries().size());
        for (int i = 0; i < minLen; i++) {
            final TraceEntry r = reference.entries().get(i);
            final TraceEntry c = candidate.entries().get(i);
            if (r.relativeTick() != c.relativeTick()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain A first-diff at index " + i + ": tick shift ref=" + r.relativeTick()
                        + " vs cand=" + c.relativeTick() + " (" + c.targetPos() + ")"
                );
            }
            if (r.subTickOrder() != c.subTickOrder()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain A first-diff at index " + i + " (tick " + r.relativeTick()
                        + "): subTickOrder mismatch ref=" + r.subTickOrder() + " vs cand=" + c.subTickOrder()
                );
            }
            if (!r.targetPos().equals(c.targetPos()) || !r.blockId().equals(c.blockId())) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain A first-diff at index " + i + " (tick " + r.relativeTick()
                        + "): order/priority inversion or target mismatch ref=" + r.targetPos() + "/" + r.blockId()
                        + " vs cand=" + c.targetPos() + "/" + c.blockId()
                );
            }
            if (r.signalValue() != c.signalValue()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain A first-diff at index " + i + " (tick " + r.relativeTick()
                        + "): signal mismatch ref=" + r.signalValue() + " vs cand=" + c.signalValue()
                );
            }
        }
        if (reference.entries().size() != candidate.entries().size()) {
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_MISMATCH,
                "Domain A length mismatch: ref=" + reference.entries().size() + " vs cand=" + candidate.entries().size()
            );
        }
        return new OracleVerdict.Decision(
            OracleVerdict.PASS,
            "Domain A exact tick-by-tick match across " + minLen + " ordered entries"
        );
    }

    private static OracleVerdict.Decision validateSingle(final TraceReport report, final String side) {
        final Set<String> ids = new HashSet<>();
        long lastTick = Long.MIN_VALUE;
        int lastSubTickOrder = Integer.MIN_VALUE;
        for (final TraceEntry e : report.entries()) {
            if (!ids.add(e.eventId())) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Duplicate eventId in " + side + ": " + e.eventId()
                );
            }
            if (e.generation() != report.expectedGeneration()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.INFRASTRUCTURE_FAILURE,
                    "Stale ack / cross-generation entry in " + side + ": entryGen=" + e.generation()
                        + " != expectedGen=" + report.expectedGeneration()
                );
            }
            if (e.relativeTick() < lastTick) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Non-monotonic tick timestamp in " + side + ": " + e.relativeTick() + " < " + lastTick
                );
            }
            if (e.relativeTick() == lastTick && e.subTickOrder() < lastSubTickOrder) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Reversed same-tick subTickOrder in " + side + " at tick " + e.relativeTick()
                        + ": " + e.subTickOrder() + " < " + lastSubTickOrder
                );
            }
            lastTick = e.relativeTick();
            lastSubTickOrder = e.subTickOrder();
        }
        return null;
    }
}

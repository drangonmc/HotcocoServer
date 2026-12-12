// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * L4 Domain B: Causal ordering and conservation judge.
 * Pairs events by stable identity, enforces pre-declared causal dependency edges (with allowed tick window),
 * and rejects lost commits, duplicate handoffs, causal inversions, and cross-generation writes.
 */
public final class DomainBCausalityJudge {

    public record CausalEvent(
        String stableId,
        long generation,
        long tick,
        int sequence,
        int deltaUnits
    ) {
        public CausalEvent {
            Objects.requireNonNull(stableId, "stableId");
        }
    }

    public record DependencyEdge(String causeId, String effectId, long maxTickWindow) {
        public DependencyEdge {
            Objects.requireNonNull(causeId, "causeId");
            Objects.requireNonNull(effectId, "effectId");
        }
    }

    public OracleVerdict.Decision evaluate(
        final long expectedGeneration,
        final int expectedNetConservationDelta,
        final List<DependencyEdge> edges,
        final List<CausalEvent> events
    ) {
        if (events == null || events.isEmpty()) {
            return new OracleVerdict.Decision(
                OracleVerdict.INFRASTRUCTURE_FAILURE,
                "Domain B missing or empty event list"
            );
        }
        final Map<String, CausalEvent> byId = new HashMap<>();
        int netDelta = 0;
        for (final CausalEvent ev : events) {
            if (ev.generation() != expectedGeneration) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain B cross-generation write: id=" + ev.stableId()
                        + " gen=" + ev.generation() + " != " + expectedGeneration
                );
            }
            if (byId.put(ev.stableId(), ev) != null) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain B duplicate handoff/commit detected for stableId=" + ev.stableId()
                );
            }
            netDelta += ev.deltaUnits();
        }
        if (netDelta != expectedNetConservationDelta) {
            return new OracleVerdict.Decision(
                OracleVerdict.FAIL_MISMATCH,
                "Domain B conservation violation: netDelta=" + netDelta + " != expected " + expectedNetConservationDelta
            );
        }
        for (final DependencyEdge edge : edges) {
            final CausalEvent cause = byId.get(edge.causeId());
            final CausalEvent effect = byId.get(edge.effectId());
            if (cause == null || effect == null) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain B missing causal endpoint: " + edge.causeId() + " -> " + edge.effectId()
                );
            }
            final long dt = effect.tick() - cause.tick();
            if (dt < 0 || (dt == 0 && effect.sequence() <= cause.sequence())) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain B causal inversion: " + edge.causeId() + "@" + cause.tick() + "#" + cause.sequence()
                        + " -> " + edge.effectId() + "@" + effect.tick() + "#" + effect.sequence()
                );
            }
            if (dt > edge.maxTickWindow()) {
                return new OracleVerdict.Decision(
                    OracleVerdict.FAIL_MISMATCH,
                    "Domain B causal window exceeded: " + edge.causeId() + " -> " + edge.effectId()
                        + " dt=" + dt + " > maxWindow=" + edge.maxTickWindow()
                );
            }
        }
        return new OracleVerdict.Decision(
            OracleVerdict.PASS,
            "Domain B passed: " + events.size() + " unique commits, " + edges.size() + " causal edges conserved"
        );
    }
}

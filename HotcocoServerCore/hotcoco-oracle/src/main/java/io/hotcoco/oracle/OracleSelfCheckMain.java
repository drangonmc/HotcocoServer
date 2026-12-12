// SPDX-License-Identifier: MIT
package io.hotcoco.oracle;

import io.hotcoco.spi.ObservationWindowReport;
import io.hotcoco.spi.Phase0BProtocol;
import io.hotcoco.spi.RedstoneObservationEvent;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/**
 * Pure Java 25 self-check runner for Phase 0B NaturalRunPhase0BJudge and L4 Domains A/B/C.
 * Clearly labeled as REPLAY_SELF_CHECK (never masquerading as live dual-end server execution).
 */
public final class OracleSelfCheckMain {

    private record CheckResult(
        String id,
        String domain,
        OracleVerdict expected,
        OracleVerdict actual,
        boolean passed,
        String reason
    ) {}

    public static void main(final String[] args) throws Exception {
        Path outJson = null;
        for (int i = 0; i < args.length - 1; i++) {
            if ("--out-json".equals(args[i])) {
                outJson = Path.of(args[i + 1]);
            }
        }

        final List<CheckResult> results = new ArrayList<>();

        // --- 1. Phase 0B Natural-Run Judge Self-Checks ---
        final NaturalRunPhase0BJudge judge = new NaturalRunPhase0BJudge();
        final ObservationWindowReport validPos = sampleReport("run-pos", "repeater_signal", 1L, "POSITIVE_SIGNAL_PASS",
            true, true, true, 16, false, false, false, true, 2, "");
        add(results, "01_natural_run_valid_positive", "PHASE0B_NATURAL", OracleVerdict.PASS, judge.judge(validPos));

        final ObservationWindowReport validNeg = sampleReport("run-neg", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, false, false, false, false, -1, "");
        add(results, "02_natural_run_valid_negative_16_ticks", "PHASE0B_NATURAL", OracleVerdict.FAIL_BROKEN_CIRCUIT_REJECTED, judge.judge(validNeg));

        add(results, "03_natural_run_missing_report", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(null));
        add(results, "04_natural_run_duplicate_run_case_id", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(validPos));

        final ObservationWindowReport unready = sampleReport("run-unready", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            false, false, false, 0, false, false, false, false, -1, "");
        add(results, "05_natural_run_unready_chunk_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(unready));

        final ObservationWindowReport shortWindow = sampleReport("run-short15", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 15, false, false, false, false, -1, "");
        add(results, "06_natural_run_interrupted_15_ticks_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(shortWindow));

        final ObservationWindowReport noInput = sampleReport("run-noinput", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, false, 16, false, false, false, false, -1, "");
        add(results, "07_natural_run_unproven_input_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(noInput));

        final ObservationWindowReport topoBreak = sampleReport("run-topo", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, true, false, false, false, -1, "");
        add(results, "08_natural_run_topology_discontinuity_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(topoBreak));

        final ObservationWindowReport staleGenEvent = new ObservationWindowReport(
            Phase0BProtocol.SCHEMA_VERSION, Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED,
            "run-stale", "repeater_signal", 2L, "POSITIVE_SIGNAL_PASS", "world-1", 10L,
            true, true, true, 100L, 100L, 16, 16, false, false, false, false, false,
            true, 101L, 102L, 1, 2, "",
            List.of(new RedstoneObservationEvent("run-stale", "repeater_signal", 1L, 1L,
                Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START, 100L, 100L, 10L, 16, 100, 16,
                "minecraft:test_block", 0, 15, "stale-gen"))
        );
        add(results, "09_natural_run_stale_generation_event_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(staleGenEvent));

        // --- 2. Domain A Self-Checks ---
        final DomainAComparator domA = new DomainAComparator();
        final DomainAComparator.TraceReport refA = new DomainAComparator.TraceReport("refA", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "17,100,16", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 2L, 0, "18,100,16", "minecraft:repeater", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 2L, 1, "19,100,16", "minecraft:redstone_wire", 15)
        ));
        add(results, "10_domainA_exact_match", "DOMAIN_A", OracleVerdict.PASS, domA.compare(refA, refA));
        add(results, "11_domainA_missing_report", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, null));

        final DomainAComparator.TraceReport dupIdA = new DomainAComparator.TraceReport("candDup", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "17,100,16", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e1", 1L, 2L, 0, "18,100,16", "minecraft:repeater", 15)
        ));
        add(results, "12_domainA_duplicate_event_id", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, dupIdA));

        final DomainAComparator.TraceReport staleAckA = new DomainAComparator.TraceReport("candStale", 2L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "17,100,16", "minecraft:redstone_wire", 15)
        ));
        add(results, "13_domainA_stale_ack_generation", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, staleAckA));

        final DomainAComparator.TraceReport plusOneTickA = new DomainAComparator.TraceReport("candShift", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "17,100,16", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 3L, 0, "18,100,16", "minecraft:repeater", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 3L, 1, "19,100,16", "minecraft:redstone_wire", 15)
        ));
        add(results, "14_domainA_plus_one_tick_shift", "DOMAIN_A", OracleVerdict.FAIL_MISMATCH, domA.compare(refA, plusOneTickA));

        final DomainAComparator.TraceReport prioInvA = new DomainAComparator.TraceReport("candInv", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "17,100,16", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 2L, 0, "19,100,16", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 2L, 1, "18,100,16", "minecraft:repeater", 15)
        ));
        add(results, "15_domainA_priority_inversion", "DOMAIN_A", OracleVerdict.FAIL_MISMATCH, domA.compare(refA, prioInvA));

        // --- 3. Domain B Self-Checks ---
        final DomainBCausalityJudge domB = new DomainBCausalityJudge();
        final List<DomainBCausalityJudge.DependencyEdge> edges = List.of(
            new DomainBCausalityJudge.DependencyEdge("handoff-out", "handoff-in", 0L)
        );
        add(results, "16_domainB_valid_causal_conservation", "DOMAIN_B", OracleVerdict.PASS, domB.evaluate(
            1L, 0, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 1, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 2, +1)
            )
        ));
        add(results, "17_domainB_duplicate_handoff", "DOMAIN_B", OracleVerdict.FAIL_MISMATCH, domB.evaluate(
            1L, 0, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 1, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 2, +1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 3, +1)
            )
        ));
        add(results, "18_domainB_causal_inversion", "DOMAIN_B", OracleVerdict.FAIL_MISMATCH, domB.evaluate(
            1L, 0, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 2, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 1, +1)
            )
        ));

        // --- 4. Domain C Self-Checks ---
        final DomainCStatEquivalence domC = new DomainCStatEquivalence();
        final List<Double> refC = List.of(10.0, 10.1, 9.9, 10.2, 9.8, 10.0, 10.1, 9.9, 10.0, 10.0);
        final List<Double> candIn = List.of(10.01, 10.09, 9.92, 10.18, 9.81, 10.02, 10.08, 9.91, 9.99, 10.01);
        final List<Double> candOut = List.of(12.0, 12.1, 11.9, 12.2, 11.8, 12.0, 12.1, 11.9, 12.0, 12.0);
        add(results, "19_domainC_in_bounds_pass", "DOMAIN_C", OracleVerdict.PASS,
            domC.evaluatePaired(refC, candIn, 0.0, 100.0, 0.25, 10));
        add(results, "20_domainC_out_of_bounds_fail", "DOMAIN_C", OracleVerdict.FAIL_MISMATCH,
            domC.evaluatePaired(refC, candOut, 0.0, 100.0, 0.25, 10));
        add(results, "21_domainC_underpowered_inconclusive", "DOMAIN_C", OracleVerdict.INCONCLUSIVE,
            domC.evaluatePaired(List.of(10.0, 10.1, 9.9), List.of(10.0, 10.1, 9.9), 0.0, 100.0, 0.25, 10));
        add(results, "22_domainC_hard_range_violation_fail", "DOMAIN_C", OracleVerdict.FAIL_MISMATCH,
            domC.evaluatePaired(List.of(10.0, 10.0), List.of(-1.0, 10.0), 0.0, 100.0, 0.25, 2));

        final long passed = results.stream().filter(CheckResult::passed).count();
        final boolean allPassed = passed == results.size();
        final String json = toJson(results, passed, allPassed);
        System.out.println(json);
        if (outJson != null) {
            Files.createDirectories(outJson.getParent());
            Files.writeString(outJson, json + "\n", StandardCharsets.UTF_8);
        }
        if (!allPassed) {
            System.exit(1);
        }
    }

    private static void add(
        final List<CheckResult> list,
        final String id,
        final String domain,
        final OracleVerdict expected,
        final OracleVerdict.Decision decision
    ) {
        list.add(new CheckResult(id, domain, expected, decision.verdict(), decision.verdict() == expected, decision.reason()));
    }

    private static ObservationWindowReport sampleReport(
        final String runId,
        final String caseId,
        final long gen,
        final String expectedOutcome,
        final boolean ready,
        final boolean triggerConfirmed,
        final boolean inputSignalObserved,
        final int validTicks,
        final boolean topoDisc,
        final boolean stall,
        final boolean tickLost,
        final boolean outputDetected,
        final int outputDelay,
        final String failReason
    ) {
        final List<RedstoneObservationEvent> events = new ArrayList<>();
        if (triggerConfirmed) {
            events.add(new RedstoneObservationEvent(runId, caseId, gen, 1L,
                Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START, 100L, 100L, 10L,
                16, 100, 16, "minecraft:test_block", 0, 15, "START"));
        }
        return new ObservationWindowReport(
            Phase0BProtocol.SCHEMA_VERSION, Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED,
            runId, caseId, gen, expectedOutcome, "world-uid-1", 10L,
            ready, triggerConfirmed, inputSignalObserved, 100L, 100L,
            validTicks, 16, topoDisc, stall, tickLost, false, false,
            outputDetected, outputDetected ? 100L + outputDelay : -1L,
            outputDetected ? 100L + outputDelay : -1L, outputDelay, outputDelay, failReason, events
        );
    }

    private static String esc(final String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
    }

    private static String toJson(final List<CheckResult> results, final long passed, final boolean allPassed) {
        final StringBuilder sb = new StringBuilder();
        sb.append("{\n");
        sb.append("  \"evidence_classification\": \"REPLAY_SELF_CHECK_ONLY\",\n");
        sb.append("  \"capability_ledger\": {\n");
        sb.append("    \"phase0b_natural_run_l3\": \"REAL_COLLECTION_AND_SELF_CHECK\",\n");
        sb.append("    \"domain_a_controlled_tick_by_tick\": \"REPLAY_SELF_CHECK_ONLY (controlled stepping deferred per Round 2)\",\n");
        sb.append("    \"domain_b_causal_conservation\": \"REPLAY_SELF_CHECK_ONLY (multi-region handoff live tests deferred to 0D)\",\n");
        sb.append("    \"domain_c_statistical_equivalence\": \"REPLAY_SELF_CHECK_ONLY (multi-seed stochastic tests deferred)\"\n");
        sb.append("  },\n");
        sb.append("  \"total_self_checks\": ").append(results.size()).append(",\n");
        sb.append("  \"passed_self_checks\": ").append(passed).append(",\n");
        sb.append("  \"all_passed\": ").append(allPassed).append(",\n");
        sb.append("  \"checks\": [\n");
        for (int i = 0; i < results.size(); i++) {
            final CheckResult r = results.get(i);
            sb.append("    {\"id\": \"").append(esc(r.id()))
              .append("\", \"domain\": \"").append(esc(r.domain()))
              .append("\", \"expected\": \"").append(r.expected().name())
              .append("\", \"actual\": \"").append(r.actual().name())
              .append("\", \"passed\": ").append(r.passed())
              .append(", \"reason\": \"").append(esc(r.reason())).append("\"}");
            if (i + 1 < results.size()) {
                sb.append(",");
            }
            sb.append("\n");
        }
        sb.append("  ]\n");
        sb.append("}");
        return sb.toString();
    }
}

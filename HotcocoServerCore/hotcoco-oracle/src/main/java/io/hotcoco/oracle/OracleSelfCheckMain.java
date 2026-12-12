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
 * Pure Java 25 self-check runner for Phase 0B NaturalRunPhase0BJudge and L4 Domains A/B/C (28 checks).
 * Explicitly includes all Phase 0B-R1 adversarial probes (subTickOrder reversal, BigInteger conservation,
 * NIST df=1 t=12.7062 small-sample CI, event-tampered ACCEPT, shortened window, changed regionId).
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
        final ObservationWindowReport validPos = sampleFullReport("run-pos", "repeater_signal", 1L, "POSITIVE_SIGNAL_PASS",
            true, true, true, 16, 16, false, false, false, true, 1, 2, 10L, false, "");
        add(results, "01_natural_run_valid_positive", "PHASE0B_NATURAL", OracleVerdict.PASS, judge.judge(validPos));

        final ObservationWindowReport validNeg = sampleFullReport("run-neg", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, 16, false, false, false, false, -1, -1, 10L, false, "");
        add(results, "02_natural_run_valid_negative_16_ticks", "PHASE0B_NATURAL", OracleVerdict.FAIL_BROKEN_CIRCUIT_REJECTED, judge.judge(validNeg));

        add(results, "03_natural_run_missing_report", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(null));
        add(results, "04_natural_run_duplicate_run_case_id", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(validPos));

        final ObservationWindowReport unready = sampleFullReport("run-unready", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            false, false, false, 0, 0, false, false, false, false, -1, -1, 10L, false, "");
        add(results, "05_natural_run_unready_chunk_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(unready));

        final ObservationWindowReport shortWindow = sampleFullReport("run-short15", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 15, 15, false, false, false, false, -1, -1, 10L, false, "");
        add(results, "06_natural_run_interrupted_15_ticks_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(shortWindow));

        final ObservationWindowReport noInput = sampleFullReport("run-noinput", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, false, 16, 16, false, false, false, false, -1, -1, 10L, false, "");
        add(results, "07_natural_run_unproven_input_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(noInput));

        final ObservationWindowReport topoBreak = sampleFullReport("run-topo", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, 16, true, false, false, false, -1, -1, 10L, false, "");
        add(results, "08_natural_run_topology_discontinuity_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(topoBreak));

        final ObservationWindowReport staleGenEvent = new ObservationWindowReport(
            Phase0BProtocol.SCHEMA_VERSION, Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED,
            "run-stale", "repeater_signal", 2L, "POSITIVE_SIGNAL_PASS", "world-1", 10L,
            true, true, true, 100L, 100L, 16, 16, false, false, false, false, false,
            true, 101L, 102L, 1, 2, "",
            List.of(new RedstoneObservationEvent("run-stale", "repeater_signal", 1L, 1L,
                Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START, 100L, 100L, 10L, 32, 100, 32,
                "minecraft:test_block", 0, 15, "stale-gen"))
        );
        add(results, "09_natural_run_stale_generation_event_infra_fail", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(staleGenEvent));

        // Phase 0B-R1 new adversarial event-recomputation checks
        final ObservationWindowReport forged16TicksOnly1Event = sampleFullReport("run-forged16", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, 1, false, false, false, false, -1, -1, 10L, false, "");
        add(results, "10_natural_run_summary_16_but_only_1_tick_event", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(forged16TicksOnly1Event));

        final ObservationWindowReport lastEventChangedRegion = sampleFullReport("run-regchg", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, 16, false, false, false, false, -1, -1, 99L, false, "");
        add(results, "11_natural_run_last_event_region_id_changed", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(lastEventChangedRegion));

        final ObservationWindowReport negWithAccept15InEvents = sampleFullReport("run-negacc", "repeater_broken", 1L, "NEGATIVE_BROKEN_REJECT",
            true, true, true, 16, 16, false, false, false, false, -1, -1, 10L, true, "");
        add(results, "12_natural_run_neg_summary_false_but_event_accept_15", "PHASE0B_NATURAL", OracleVerdict.INFRASTRUCTURE_FAILURE, judge.judge(negWithAccept15InEvents));

        // --- 2. Domain A Self-Checks ---
        final DomainAComparator domA = new DomainAComparator();
        final DomainAComparator.TraceReport refA = new DomainAComparator.TraceReport("refA", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 2L, 0, "34,100,32", "minecraft:repeater", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 2L, 1, "35,100,32", "minecraft:redstone_wire", 15)
        ));
        add(results, "13_domainA_exact_match", "DOMAIN_A", OracleVerdict.PASS, domA.compare(refA, refA));
        add(results, "14_domainA_missing_report", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, null));

        final DomainAComparator.TraceReport dupIdA = new DomainAComparator.TraceReport("candDup", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e1", 1L, 2L, 0, "34,100,32", "minecraft:repeater", 15)
        ));
        add(results, "15_domainA_duplicate_event_id", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, dupIdA));

        final DomainAComparator.TraceReport staleAckA = new DomainAComparator.TraceReport("candStale", 2L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15)
        ));
        add(results, "16_domainA_stale_ack_generation", "DOMAIN_A", OracleVerdict.INFRASTRUCTURE_FAILURE, domA.compare(refA, staleAckA));

        final DomainAComparator.TraceReport plusOneTickA = new DomainAComparator.TraceReport("candShift", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 3L, 0, "34,100,32", "minecraft:repeater", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 3L, 1, "35,100,32", "minecraft:redstone_wire", 15)
        ));
        add(results, "17_domainA_plus_one_tick_shift", "DOMAIN_A", OracleVerdict.FAIL_MISMATCH, domA.compare(refA, plusOneTickA));

        final DomainAComparator.TraceReport prioInvA = new DomainAComparator.TraceReport("candInv", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 2L, 0, "35,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 2L, 1, "34,100,32", "minecraft:repeater", 15)
        ));
        add(results, "18_domainA_priority_inversion", "DOMAIN_A", OracleVerdict.FAIL_MISMATCH, domA.compare(refA, prioInvA));

        // Phase 0B-R1 Astra counterexample: same array order, reversed same-tick subTickOrder
        final DomainAComparator.TraceReport reversedSubTickA = new DomainAComparator.TraceReport("candSubRev", 1L, List.of(
            new DomainAComparator.TraceEntry("e1", 1L, 0L, 0, "33,100,32", "minecraft:redstone_wire", 15),
            new DomainAComparator.TraceEntry("e2", 1L, 2L, 1, "34,100,32", "minecraft:repeater", 15),
            new DomainAComparator.TraceEntry("e3", 1L, 2L, 0, "35,100,32", "minecraft:redstone_wire", 15)
        ));
        add(results, "19_domainA_same_tick_subtickorder_reversed", "DOMAIN_A", OracleVerdict.FAIL_MISMATCH, domA.compare(refA, reversedSubTickA));

        // --- 3. Domain B Self-Checks ---
        final DomainBCausalityJudge domB = new DomainBCausalityJudge();
        final List<DomainBCausalityJudge.DependencyEdge> edges = List.of(
            new DomainBCausalityJudge.DependencyEdge("handoff-out", "handoff-in", 0L)
        );
        add(results, "20_domainB_valid_causal_conservation", "DOMAIN_B", OracleVerdict.PASS, domB.evaluate(
            1L, 0L, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 1, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 2, +1)
            )
        ));
        add(results, "21_domainB_duplicate_handoff", "DOMAIN_B", OracleVerdict.FAIL_MISMATCH, domB.evaluate(
            1L, 0L, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 1, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 2, +1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 3, +1)
            )
        ));
        add(results, "22_domainB_causal_inversion", "DOMAIN_B", OracleVerdict.FAIL_MISMATCH, domB.evaluate(
            1L, 0L, edges, List.of(
                new DomainBCausalityJudge.CausalEvent("handoff-out", 1L, 10L, 2, -1),
                new DomainBCausalityJudge.CausalEvent("handoff-in", 1L, 10L, 1, +1)
            )
        ));
        // Phase 0B-R1 Astra counterexample: int32 overflow (MAX_VALUE + MAX_VALUE + 2 wraps to 0 in int32!)
        add(results, "23_domainB_int32_overflow_conservation_breach", "DOMAIN_B", OracleVerdict.FAIL_MISMATCH, domB.evaluate(
            1L, 0L, List.of(), List.of(
                new DomainBCausalityJudge.CausalEvent("ov-1", 1L, 10L, 1, Integer.MAX_VALUE),
                new DomainBCausalityJudge.CausalEvent("ov-2", 1L, 10L, 2, Integer.MAX_VALUE),
                new DomainBCausalityJudge.CausalEvent("ov-3", 1L, 10L, 3, 2)
            )
        ));

        // --- 4. Domain C Self-Checks ---
        final DomainCStatEquivalence domC = new DomainCStatEquivalence();
        final List<Double> refC = List.of(10.0, 10.1, 9.9, 10.2, 9.8, 10.0, 10.1, 9.9, 10.0, 10.0);
        final List<Double> candIn = List.of(10.01, 10.09, 9.92, 10.18, 9.81, 10.02, 10.08, 9.91, 9.99, 10.01);
        final List<Double> candOut = List.of(12.0, 12.1, 11.9, 12.2, 11.8, 12.0, 12.1, 11.9, 12.0, 12.0);
        add(results, "24_domainC_in_bounds_pass", "DOMAIN_C", OracleVerdict.PASS,
            domC.evaluatePaired(refC, candIn, 0.0, 100.0, 0.25, 10));
        add(results, "25_domainC_out_of_bounds_fail", "DOMAIN_C", OracleVerdict.FAIL_MISMATCH,
            domC.evaluatePaired(refC, candOut, 0.0, 100.0, 0.25, 10));
        add(results, "26_domainC_underpowered_inconclusive", "DOMAIN_C", OracleVerdict.INCONCLUSIVE,
            domC.evaluatePaired(List.of(10.0, 10.1, 9.9), List.of(10.0, 10.1, 9.9), 0.0, 100.0, 0.25, 10));
        add(results, "27_domainC_hard_range_violation_fail", "DOMAIN_C", OracleVerdict.FAIL_MISMATCH,
            domC.evaluatePaired(List.of(10.0, 10.0), List.of(-1.0, 10.0), 0.0, 100.0, 0.25, 2));
        // Phase 0B-R1 Astra counterexample: n=2 (df=1) MUST use NIST t=12.7062 (CI [-0.585, 0.685] -> INCONCLUSIVE, NOT PASS!)
        add(results, "28_domainC_df1_nist_t_12_706_prevents_false_pass", "DOMAIN_C", OracleVerdict.INCONCLUSIVE,
            domC.evaluatePaired(List.of(10.0, 10.0), List.of(10.0, 10.1), 0.0, 100.0, 0.25, 2));

        final long passed = results.stream().filter(CheckResult::passed).count();
        final boolean allPassed = passed == results.size();
        final String json = toJson(results, passed, allPassed);
        System.out.println(json);
        if (outJson != null) {
            if (outJson.getParent() != null) {
                Files.createDirectories(outJson.getParent());
            }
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

    private static ObservationWindowReport sampleFullReport(
        final String runId,
        final String caseId,
        final long gen,
        final String expectedOutcome,
        final boolean ready,
        final boolean triggerConfirmed,
        final boolean inputSignalObserved,
        final int summaryValidTicks,
        final int actualTickEndEvents,
        final boolean topoDisc,
        final boolean stall,
        final boolean tickLost,
        final boolean outputDetected,
        final int logicalDelay,
        final int redstoneDelay,
        final long lastEventRegionId,
        final boolean injectAccept15OnLastNegEvent,
        final String failReason
    ) {
        final List<RedstoneObservationEvent> events = new ArrayList<>();
        long seq = 1L;
        if (inputSignalObserved) {
            events.add(new RedstoneObservationEvent(runId, caseId, gen, seq++,
                Phase0BProtocol.ObservationPhase.IN_TICK_REDSTONE_EDGE, 100L, 100L, 10L,
                33, 100, 32, "minecraft:redstone_wire", 0, 15, "BlockRedstoneEvent"));
        }
        if (triggerConfirmed) {
            events.add(new RedstoneObservationEvent(runId, caseId, gen, seq++,
                Phase0BProtocol.ObservationPhase.EXECUTOR_TRIGGER_START, 100L, 100L, 10L,
                32, 100, 32, "minecraft:test_block[mode=start]", 0, 15, "START"));
        }
        for (int t = 1; t <= actualTickEndEvents; t++) {
            final long reg = (t == actualTickEndEvents) ? lastEventRegionId : 10L;
            final boolean isLit = (outputDetected && t >= logicalDelay)
                || (injectAccept15OnLastNegEvent && t == actualTickEndEvents);
            final int sig = isLit ? 15 : 0;
            events.add(new RedstoneObservationEvent(runId, caseId, gen, seq++,
                Phase0BProtocol.ObservationPhase.REGION_TICK_END, 100L + t, 101L + t, reg,
                36, 100, 32, "minecraft:test_block[mode=accept]", sig, sig, "tick=" + t));
        }
        return new ObservationWindowReport(
            Phase0BProtocol.SCHEMA_VERSION, Phase0BProtocol.MODE_NATURAL_RUN_OBSERVED,
            runId, caseId, gen, expectedOutcome, "world-uid-1", 10L,
            ready, triggerConfirmed, inputSignalObserved, 100L, 100L,
            summaryValidTicks, 16, topoDisc, stall, tickLost, true, true,
            outputDetected, outputDetected ? 100L + logicalDelay : -1L,
            outputDetected ? 100L + redstoneDelay : -1L, logicalDelay, redstoneDelay, failReason, events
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

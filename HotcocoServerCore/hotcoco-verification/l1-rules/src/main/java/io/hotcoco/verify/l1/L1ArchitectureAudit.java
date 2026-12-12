// SPDX-License-Identifier: MIT
package io.hotcoco.verify.l1;

import java.io.IOException;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.constantpool.ClassEntry;
import java.lang.classfile.constantpool.MemberRefEntry;
import java.lang.classfile.constantpool.PoolEntry;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * L1 Static Bytecode & Architecture Rule Verifier (uses standard JDK 25 java.lang.classfile API).
 *
 * Enforces:
 *   R1 (layer1_zero_nms_bukkit): hotcoco-spi & hotcoco-oracle bytecode contain ZERO references to
 *      net/minecraft/*, org/bukkit/*, io/papermc/*, or ca/spottedleaf/*.
 *   R2 (layer1_zero_blocking_wait): hotcoco-spi & hotcoco-oracle bytecode contain ZERO calls to
 *      Thread.sleep, CompletableFuture.get/join, or Object.wait.
 *   R3 (observer_strictly_read_only): phase0b-observer bytecode contains ZERO calls to world-mutating
 *      APIs (setType, setBlockData, setBlock, dispatchCommand, updateNeighborsAt, scheduleTick,
 *      TestBlockEntity.trigger/reset/setPowered, addPluginChunkTicket, setChunkForceLoaded).
 *   R4 (executor_observer_decoupled): phase0b-executor bytecode contains ZERO references to
 *      io/hotcoco/verify/observer/* (communicates strictly via Layer 1 io/hotcoco/spi/ReadOnlyObserverPort).
 *   R5 (craftplayer_raw_gap_baseline): Honestly records upstream CraftPlayer public method vs
 *      ensureTickThread baseline gap WITHOUT claiming Iteration 4 fixes are completed.
 */
public final class L1ArchitectureAudit {

    private static final List<String> FORBIDDEN_LAYER1_PREFIXES = List.of(
        "net/minecraft/",
        "org/bukkit/",
        "io/papermc/",
        "ca/spottedleaf/"
    );

    private static final Set<String> FORBIDDEN_BLOCKING_CALLS = Set.of(
        "java/lang/Thread#sleep",
        "java/util/concurrent/CompletableFuture#get",
        "java/util/concurrent/CompletableFuture#join",
        "java/lang/Object#wait"
    );

    private static final Set<String> FORBIDDEN_OBSERVER_MUTATIONS = Set.of(
        "setType",
        "setBlockData",
        "setBlock",
        "dispatchCommand",
        "breakNaturally",
        "updateNeighborsAt",
        "scheduleTick",
        "addPluginChunkTicket",
        "removePluginChunkTicket",
        "setChunkForceLoaded",
        "trigger",
        "reset",
        "setPowered"
    );

    private record RuleOutcome(String ruleId, boolean passed, int classesScanned, List<String> violations) {}

    public static void main(final String[] args) throws Exception {
        final List<Path> layer1Dirs = new ArrayList<>();
        Path observerDir = null;
        Path executorDir = null;
        Path craftPlayerSrc = null;
        Path outJson = null;

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--layer1-dir" -> layer1Dirs.add(Path.of(args[++i]));
                case "--observer-dir" -> observerDir = Path.of(args[++i]);
                case "--executor-dir" -> executorDir = Path.of(args[++i]);
                case "--craftplayer-src" -> craftPlayerSrc = Path.of(args[++i]);
                case "--out-json" -> outJson = Path.of(args[++i]);
                default -> throw new IllegalArgumentException("Unknown argument: " + args[i]);
            }
        }

        final List<RuleOutcome> outcomes = new ArrayList<>();

        // R1 & R2: Layer 1 zero NMS/Bukkit & zero blocking waits
        final List<Path> layer1Classes = collectClassFiles(layer1Dirs);
        if (layer1Classes.isEmpty()) {
            throw new IllegalStateException("FAIL: No Layer 1 .class files found to audit!");
        }
        outcomes.add(auditLayer1NoNmsBukkit(layer1Classes));
        outcomes.add(auditLayer1NoBlockingWait(layer1Classes));

        // R3: Observer strictly read-only
        if (observerDir != null) {
            final List<Path> obsClasses = collectClassFiles(List.of(observerDir));
            if (obsClasses.isEmpty()) {
                throw new IllegalStateException("FAIL: No observer .class files found!");
            }
            outcomes.add(auditObserverReadOnly(obsClasses));
        }

        // R4: Executor strictly decoupled from observer implementation
        if (executorDir != null) {
            final List<Path> execClasses = collectClassFiles(List.of(executorDir));
            if (execClasses.isEmpty()) {
                throw new IllegalStateException("FAIL: No executor .class files found!");
            }
            outcomes.add(auditExecutorDecoupled(execClasses));
        }

        // R5: CraftPlayer baseline gap (informational baseline recording; NOT claimed fixed in 0B)
        int craftPlayerPublicMethods = -1;
        int craftPlayerEnsureTickThreadCalls = -1;
        if (craftPlayerSrc != null && Files.isRegularFile(craftPlayerSrc)) {
            final String src = Files.readString(craftPlayerSrc, StandardCharsets.UTF_8);
            craftPlayerPublicMethods = countMatches(src, "(?m)^\\s+public\\s+[^\\n(]+\\(");
            craftPlayerEnsureTickThreadCalls = countMatches(src, "ensureTickThread");
        }

        final boolean allPassed = outcomes.stream().allMatch(RuleOutcome::passed);
        final String json = renderJson(outcomes, allPassed, craftPlayerPublicMethods, craftPlayerEnsureTickThreadCalls);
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

    private static List<Path> collectClassFiles(final List<Path> dirs) throws IOException {
        final List<Path> out = new ArrayList<>();
        for (final Path dir : dirs) {
            if (!Files.isDirectory(dir)) {
                continue;
            }
            try (Stream<Path> walk = Files.walk(dir)) {
                walk.filter(p -> p.toString().endsWith(".class")).sorted().forEach(out::add);
            }
        }
        return out;
    }

    private static RuleOutcome auditLayer1NoNmsBukkit(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof ClassEntry ce) {
                    final String name = ce.asInternalName();
                    for (final String prefix : FORBIDDEN_LAYER1_PREFIXES) {
                        if (name.startsWith(prefix)) {
                            violations.add(ownerName + " references forbidden class " + name);
                        }
                    }
                }
            }
        }
        return new RuleOutcome("R1_layer1_zero_nms_bukkit", violations.isEmpty(), classes.size(), violations);
    }

    private static RuleOutcome auditLayer1NoBlockingWait(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof MemberRefEntry mre) {
                    final String sig = mre.owner().asInternalName() + "#" + mre.name().stringValue();
                    if (FORBIDDEN_BLOCKING_CALLS.contains(sig)) {
                        violations.add(ownerName + " calls forbidden blocking API " + sig);
                    }
                }
            }
        }
        return new RuleOutcome("R2_layer1_zero_blocking_wait", violations.isEmpty(), classes.size(), violations);
    }

    private static RuleOutcome auditObserverReadOnly(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            if (!ownerName.startsWith("io/hotcoco/verify/observer/")) {
                continue;
            }
            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof MemberRefEntry mre) {
                    final String targetOwner = mre.owner().asInternalName();
                    final String method = mre.name().stringValue();
                    if ((targetOwner.startsWith("org/bukkit/") || targetOwner.startsWith("net/minecraft/"))
                        && FORBIDDEN_OBSERVER_MUTATIONS.contains(method)) {
                        violations.add(ownerName + " calls forbidden world-mutating API " + targetOwner + "#" + method);
                    }
                }
            }
        }
        return new RuleOutcome("R3_observer_strictly_read_only", violations.isEmpty(), classes.size(), violations);
    }

    private static RuleOutcome auditExecutorDecoupled(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof ClassEntry ce) {
                    final String name = ce.asInternalName();
                    if (name.startsWith("io/hotcoco/verify/observer/")) {
                        violations.add(ownerName + " directly couples to observer implementation " + name);
                    }
                }
            }
        }
        return new RuleOutcome("R4_executor_observer_decoupled", violations.isEmpty(), classes.size(), violations);
    }

    private static int countMatches(final String src, final String regex) {
        final Matcher m = Pattern.compile(regex).matcher(src);
        int count = 0;
        while (m.find()) {
            count++;
        }
        return count;
    }

    private static String esc(final String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
    }

    private static String renderJson(
        final List<RuleOutcome> outcomes,
        final boolean allPassed,
        final int craftPlayerMethods,
        final int craftPlayerEnsureChecks
    ) {
        final StringBuilder sb = new StringBuilder();
        sb.append("{\n");
        sb.append("  \"auditor\": \"L1ArchitectureAudit (JDK 25 java.lang.classfile bytecode scanner)\",\n");
        sb.append("  \"all_rules_passed\": ").append(allPassed).append(",\n");
        sb.append("  \"rules\": [\n");
        for (int i = 0; i < outcomes.size(); i++) {
            final RuleOutcome o = outcomes.get(i);
            sb.append("    {\"rule_id\": \"").append(esc(o.ruleId()))
              .append("\", \"passed\": ").append(o.passed())
              .append(", \"classes_scanned\": ").append(o.classesScanned())
              .append(", \"violations\": [");
            for (int j = 0; j < o.violations().size(); j++) {
                if (j > 0) sb.append(", ");
                sb.append("\"").append(esc(o.violations().get(j))).append("\"");
            }
            sb.append("]}");
            if (i + 1 < outcomes.size()) sb.append(",");
            sb.append("\n");
        }
        sb.append("  ],\n");
        sb.append("  \"craftplayer_ownership_baseline_gap\": {\n");
        sb.append("    \"status\": \"BASELINE_GAP_RECORDED_NOT_FIXED_IN_0B\",\n");
        sb.append("    \"public_methods_observed\": ").append(craftPlayerMethods).append(",\n");
        sb.append("    \"ensureTickThread_calls_observed\": ").append(craftPlayerEnsureChecks).append(",\n");
        sb.append("    \"note\": \"Per docs/05 §2.1, Phase 0B only verifies L1 rules and records the raw upstream CraftPlayer ownership gap; fixes are deferred to Iteration 4.\"\n");
        sb.append("  }\n");
        sb.append("}");
        return sb.toString();
    }
}

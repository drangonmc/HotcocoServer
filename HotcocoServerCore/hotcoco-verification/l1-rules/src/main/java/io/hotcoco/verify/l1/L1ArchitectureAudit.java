// SPDX-License-Identifier: MIT
package io.hotcoco.verify.l1;

import java.io.IOException;
import java.lang.classfile.Attributes;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.CodeElement;
import java.lang.classfile.FieldModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.constantpool.ClassEntry;
import java.lang.classfile.constantpool.MemberRefEntry;
import java.lang.classfile.constantpool.NameAndTypeEntry;
import java.lang.classfile.constantpool.PoolEntry;
import java.lang.classfile.instruction.FieldInstruction;
import java.lang.classfile.instruction.InvokeInstruction;
import java.lang.classfile.instruction.TypeCheckInstruction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * L1 Static Bytecode & Architecture Rule Verifier (JDK 25 java.lang.classfile API, Phase 0B-R1 hardened).
 *
 * Enforces:
 *   R1 (layer1_zero_nms_bukkit): Scans ALL class entries, field descriptors, method descriptors,
 *      generic Signature attributes, member refs, and bytecode instructions in hotcoco-spi & hotcoco-oracle
 *      for ANY reference to net/minecraft/*, org/bukkit/*, io/papermc/*, or ca/spottedleaf/*.
 *   R2 (layer1_zero_blocking_wait): Scans ALL class/interface member refs and InvokeInstructions in
 *      hotcoco-spi & hotcoco-oracle for blocking calls (Thread.sleep/join, Object.wait, Future.get,
 *      CompletableFuture.get/join, LockSupport.park*, CountDownLatch/CyclicBarrier/Condition.await,
 *      Semaphore.acquire, BlockingQueue.take/put).
 *   R3 (observer_strictly_read_only): Uses an EXPLICIT STRICT READ-ONLY ALLOWLIST (NOT a denylist!)
 *      for EVERY org/bukkit/*, net/minecraft/*, io/papermc/*, and ca/spottedleaf/* method call or field
 *      write inside io/hotcoco/verify/observer/*. Any non-allowlisted Minecraft/Bukkit/Paper/Folia call
 *      (e.g. World.setTime, Block.setType, spawnEntity, TestBlockEntity.trigger) is rejected immediately.
 *   R4 (executor_observer_decoupled): Scans ALL class entries, field/method descriptors, generic signatures,
 *      and instructions in phase0b-executor for ANY reference to io/hotcoco/verify/observer/*.
 *   R5 (craftplayer_raw_gap_baseline): Honestly records upstream CraftPlayer ownership baseline gap.
 */
public final class L1ArchitectureAudit {

    private static final Pattern DESCRIPTOR_CLASS_PATTERN = Pattern.compile("L([A-Za-z0-9_/$]+);");

    private static final List<String> FORBIDDEN_LAYER1_PREFIXES = List.of(
        "net/minecraft/",
        "org/bukkit/",
        "io/papermc/",
        "ca/spottedleaf/"
    );

    private static final Set<String> FORBIDDEN_BLOCKING_CALLS = Set.of(
        "java/lang/Thread#sleep",
        "java/lang/Thread#join",
        "java/lang/Object#wait",
        "java/util/concurrent/Future#get",
        "java/util/concurrent/CompletableFuture#get",
        "java/util/concurrent/CompletableFuture#join",
        "java/util/concurrent/CountDownLatch#await",
        "java/util/concurrent/CyclicBarrier#await",
        "java/util/concurrent/Semaphore#acquire",
        "java/util/concurrent/Semaphore#acquireUninterruptibly",
        "java/util/concurrent/BlockingQueue#take",
        "java/util/concurrent/BlockingQueue#put",
        "java/util/concurrent/locks/Condition#await",
        "java/util/concurrent/locks/Condition#awaitUninterruptibly",
        "java/util/concurrent/locks/Condition#awaitNanos",
        "java/util/concurrent/locks/Condition#awaitUntil",
        "java/util/concurrent/locks/LockSupport#park",
        "java/util/concurrent/locks/LockSupport#parkNanos",
        "java/util/concurrent/locks/LockSupport#parkUntil"
    );

    /**
     * Explicit, minimal, audited READ-ONLY allowlist for observer calls into Bukkit/Paper/Folia/NMS.
     * Any other method call into org/bukkit/*, net/minecraft/*, io/papermc/*, ca/spottedleaf/* is REJECTED.
     */
    private static final Set<String> ALLOWED_OBSERVER_HOST_CALLS = Set.of(
        // Plugin lifecycle & read-only service/event registration
        "org/bukkit/plugin/java/JavaPlugin#<init>",
        "org/bukkit/plugin/java/JavaPlugin#getLogger",
        "org/bukkit/Bukkit#getServicesManager",
        "org/bukkit/Bukkit#getPluginManager",
        "org/bukkit/Bukkit#getWorld",
        "org/bukkit/Bukkit#isOwnedByCurrentRegion",
        "org/bukkit/plugin/ServicesManager#register",
        "org/bukkit/plugin/ServicesManager#unregisterAll",
        "org/bukkit/plugin/PluginManager#registerEvents",
        // Read-only world/chunk/block/redstone inspection
        "org/bukkit/World#getUID",
        "org/bukkit/World#getName",
        "org/bukkit/World#isChunkLoaded",
        "org/bukkit/World#getChunkAt",
        "org/bukkit/World#getBlockAt",
        "org/bukkit/Chunk#getLoadLevel",
        "org/bukkit/Chunk$LoadLevel#name",
        "org/bukkit/block/Block#getWorld",
        "org/bukkit/block/Block#getX",
        "org/bukkit/block/Block#getY",
        "org/bukkit/block/Block#getZ",
        "org/bukkit/block/Block#getType",
        "org/bukkit/block/Block#getBlockData",
        "org/bukkit/Material#getKey",
        "org/bukkit/NamespacedKey#toString",
        "org/bukkit/block/data/AnaloguePowerable#getPower",
        "org/bukkit/event/block/BlockRedstoneEvent#getBlock",
        "org/bukkit/event/block/BlockRedstoneEvent#getOldCurrent",
        "org/bukkit/event/block/BlockRedstoneEvent#getNewCurrent",
        // Read-only NMS / Folia region & real tick-readiness queries
        "org/bukkit/craftbukkit/CraftWorld#getHandle",
        "net/minecraft/server/level/ServerLevel#isPositionTickingWithEntitiesLoaded",
        "net/minecraft/server/level/ServerLevel#getBlockEntity",
        "net/minecraft/core/BlockPos#<init>",
        "net/minecraft/world/level/block/entity/TestBlockEntity#isPowered",
        "net/minecraft/world/level/block/entity/TestBlockEntity#hasTriggered",
        "io/papermc/paper/threadedregions/TickRegionScheduler#getCurrentRegion",
        "io/papermc/paper/threadedregions/TickRegionScheduler#getCurrentRegionizedWorldData",
        "io/papermc/paper/threadedregions/ThreadedRegionizer$ThreadedRegion#getData",
        "io/papermc/paper/threadedregions/TickRegions$TickRegionData#getCurrentTick",
        "io/papermc/paper/threadedregions/RegionizedWorldData#getRedstoneGameTime",
        "ca/spottedleaf/moonrise/common/util/TickThread#isTickThreadFor",
        "ca/spottedleaf/moonrise/common/util/CoordinateUtils#getChunkKey"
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

        final List<Path> layer1Classes = collectClassFiles(layer1Dirs);
        if (layer1Classes.isEmpty()) {
            throw new IllegalStateException("FAIL: No Layer 1 .class files found to audit!");
        }
        outcomes.add(auditForbiddenClassPrefixes("R1_layer1_zero_nms_bukkit", layer1Classes, FORBIDDEN_LAYER1_PREFIXES));
        outcomes.add(auditLayer1NoBlockingWait(layer1Classes));

        if (observerDir != null) {
            final List<Path> obsClasses = collectClassFiles(List.of(observerDir));
            if (obsClasses.isEmpty()) {
                throw new IllegalStateException("FAIL: No observer .class files found!");
            }
            outcomes.add(auditObserverReadOnlyAllowlist(obsClasses));
        }

        if (executorDir != null) {
            final List<Path> execClasses = collectClassFiles(List.of(executorDir));
            if (execClasses.isEmpty()) {
                throw new IllegalStateException("FAIL: No executor .class files found!");
            }
            outcomes.add(auditForbiddenClassPrefixes(
                "R4_executor_observer_decoupled",
                execClasses,
                List.of("io/hotcoco/verify/observer/")
            ));
        }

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

    /**
     * Collects EVERY internal class name referenced anywhere in a .class file:
     * constant pool ClassEntry, MemberRefEntry owner+descriptor, NameAndTypeEntry descriptor,
     * superclass, interfaces, field descriptors + generic signatures, method descriptors + generic signatures,
     * and bytecode instructions.
     */
    private static Set<String> extractAllReferencedClasses(final ClassModel cm) {
        final Set<String> refs = new LinkedHashSet<>();

        cm.superclass().ifPresent(s -> refs.add(s.asInternalName()));
        for (final ClassEntry iface : cm.interfaces()) {
            refs.add(iface.asInternalName());
        }
        cm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));

        for (final PoolEntry entry : cm.constantPool()) {
            if (entry instanceof ClassEntry ce) {
                final String n = ce.asInternalName();
                if (n.contains("L") && n.endsWith(";")) {
                    extractDescriptorClasses(n, refs);
                } else {
                    refs.add(n);
                }
            } else if (entry instanceof MemberRefEntry mre) {
                refs.add(mre.owner().asInternalName());
                extractDescriptorClasses(mre.type().stringValue(), refs);
            } else if (entry instanceof NameAndTypeEntry nat) {
                extractDescriptorClasses(nat.type().stringValue(), refs);
            }
        }

        for (final FieldModel fm : cm.fields()) {
            extractDescriptorClasses(fm.fieldType().stringValue(), refs);
            fm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));
        }

        for (final MethodModel mm : cm.methods()) {
            extractDescriptorClasses(mm.methodType().stringValue(), refs);
            mm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));
            mm.code().ifPresent(code -> {
                for (final CodeElement el : code) {
                    if (el instanceof InvokeInstruction inv) {
                        refs.add(inv.owner().asInternalName());
                        extractDescriptorClasses(inv.type().stringValue(), refs);
                    } else if (el instanceof FieldInstruction fi) {
                        refs.add(fi.owner().asInternalName());
                        extractDescriptorClasses(fi.type().stringValue(), refs);
                    } else if (el instanceof TypeCheckInstruction tci) {
                        refs.add(tci.type().asInternalName());
                    }
                }
            });
        }
        return refs;
    }

    private static void extractDescriptorClasses(final String descriptorOrSig, final Set<String> out) {
        final Matcher m = DESCRIPTOR_CLASS_PATTERN.matcher(descriptorOrSig);
        while (m.find()) {
            out.add(m.group(1));
        }
        // Generic signatures can contain Lpkg/Cls<...>; (no immediate ';' before '<')
        int idx = 0;
        while ((idx = descriptorOrSig.indexOf('L', idx)) >= 0) {
            int end = idx + 1;
            while (end < descriptorOrSig.length()) {
                final char ch = descriptorOrSig.charAt(end);
                if (ch == ';' || ch == '<') {
                    break;
                }
                if (!(Character.isLetterOrDigit(ch) || ch == '/' || ch == '_' || ch == '$')) {
                    end = -1;
                    break;
                }
                end++;
            }
            if (end > idx + 1 && end < descriptorOrSig.length() && (descriptorOrSig.charAt(end) == ';' || descriptorOrSig.charAt(end) == '<')) {
                out.add(descriptorOrSig.substring(idx + 1, end));
                idx = end + 1;
            } else {
                idx++;
            }
        }
    }

    private static RuleOutcome auditForbiddenClassPrefixes(
        final String ruleId,
        final List<Path> classes,
        final List<String> forbiddenPrefixes
    ) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            for (final String ref : extractAllReferencedClasses(cm)) {
                for (final String prefix : forbiddenPrefixes) {
                    if (ref.startsWith(prefix)) {
                        violations.add(ownerName + " references forbidden class/type " + ref);
                    }
                }
            }
        }
        return new RuleOutcome(ruleId, violations.isEmpty(), classes.size(), violations);
    }

    private static RuleOutcome auditLayer1NoBlockingWait(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            final Set<String> seenSigs = new LinkedHashSet<>();
            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof MemberRefEntry mre) {
                    seenSigs.add(mre.owner().asInternalName() + "#" + mre.name().stringValue());
                }
            }
            for (final MethodModel mm : cm.methods()) {
                mm.code().ifPresent(code -> {
                    for (final CodeElement el : code) {
                        if (el instanceof InvokeInstruction inv) {
                            seenSigs.add(inv.owner().asInternalName() + "#" + inv.name().stringValue());
                        }
                    }
                });
            }
            for (final String sig : seenSigs) {
                if (FORBIDDEN_BLOCKING_CALLS.contains(sig)) {
                    violations.add(ownerName + " calls forbidden blocking API " + sig);
                }
            }
        }
        return new RuleOutcome("R2_layer1_zero_blocking_wait", violations.isEmpty(), classes.size(), violations);
    }

    private static boolean isHostPackage(final String internalOwner) {
        for (final String prefix : FORBIDDEN_LAYER1_PREFIXES) {
            if (internalOwner.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    private static RuleOutcome auditObserverReadOnlyAllowlist(final List<Path> classes) throws IOException {
        final List<String> violations = new ArrayList<>();
        int scanned = 0;
        for (final Path p : classes) {
            final ClassModel cm = ClassFile.of().parse(p);
            final String ownerName = cm.thisClass().asInternalName();
            if (!ownerName.startsWith("io/hotcoco/verify/observer/")) {
                continue;
            }
            scanned++;
            for (final MethodModel mm : cm.methods()) {
                mm.code().ifPresent(code -> {
                    for (final CodeElement el : code) {
                        if (el instanceof InvokeInstruction inv) {
                            final String targetOwner = inv.owner().asInternalName();
                            final String sig = targetOwner + "#" + inv.name().stringValue();
                            if (isHostPackage(targetOwner) && !ALLOWED_OBSERVER_HOST_CALLS.contains(sig)) {
                                violations.add(ownerName + " calls non-allowlisted host API " + sig);
                            }
                        } else if (el instanceof FieldInstruction fi) {
                            final String targetOwner = fi.owner().asInternalName();
                            final String op = fi.opcode().name();
                            if (isHostPackage(targetOwner) && (op.startsWith("PUTFIELD") || op.startsWith("PUTSTATIC"))) {
                                violations.add(ownerName + " writes host field " + targetOwner + "#" + fi.name().stringValue());
                            }
                        }
                    }
                });
            }
        }
        return new RuleOutcome("R3_observer_strictly_read_only", violations.isEmpty(), scanned, violations);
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
        sb.append("  \"auditor\": \"L1ArchitectureAudit (JDK 25 java.lang.classfile full-descriptor & read-only-allowlist scanner)\",\n");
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

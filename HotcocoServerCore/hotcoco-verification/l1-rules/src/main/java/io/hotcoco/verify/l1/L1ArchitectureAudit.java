// SPDX-License-Identifier: MIT
package io.hotcoco.verify.l1;

import java.io.IOException;
import java.io.InputStream;
import java.lang.classfile.Annotation;
import java.lang.classfile.AnnotationElement;
import java.lang.classfile.AnnotationValue;
import java.lang.classfile.Attributes;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.CodeElement;
import java.lang.classfile.FieldModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.TypeAnnotation;
import java.lang.classfile.attribute.RecordComponentInfo;
import java.lang.classfile.constantpool.ClassEntry;
import java.lang.classfile.constantpool.InterfaceMethodRefEntry;
import java.lang.classfile.constantpool.MemberRefEntry;
import java.lang.classfile.constantpool.MethodHandleEntry;
import java.lang.classfile.constantpool.MethodRefEntry;
import java.lang.classfile.constantpool.NameAndTypeEntry;
import java.lang.classfile.constantpool.PoolEntry;
import java.lang.classfile.instruction.FieldInstruction;
import java.lang.classfile.instruction.InvokeDynamicInstruction;
import java.lang.classfile.instruction.InvokeInstruction;
import java.lang.classfile.instruction.TypeCheckInstruction;
import java.lang.constant.ConstantDesc;
import java.lang.constant.DirectMethodHandleDesc;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Exchanger;
import java.util.concurrent.Future;
import java.util.concurrent.Phaser;
import java.util.concurrent.Semaphore;
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.LockSupport;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * L1 Static Bytecode & Architecture Rule Verifier (JDK 25 java.lang.classfile API, Phase 0B-R2 hardened).
 *
 * Enforces:
 *   R1 (layer1_zero_nms_bukkit): Scans ALL class entries, field/method/record descriptors, generic Signatures,
 *      annotations (class/field/method/param/type/default, including Class<?> literals such as @Ann(World.class)),
 *      member refs, method handles, invokedynamic bootstrap args, and instructions in hotcoco-spi & hotcoco-oracle.
 *   R2 (layer1_zero_blocking_wait): Scans ALL class/interface member refs, InvokeInstructions, MethodHandleEntries,
 *      and InvokeDynamicInstruction bootstrap DirectMethodHandleDescs using real JDK type-hierarchy inspection
 *      (catching FutureTask.get, LinkedBlockingQueue.take, CompletableFuture.join, Thread.sleep/join, LockSupport.park*,
 *      CountDownLatch/CyclicBarrier/Condition/Phaser.await*, Semaphore.acquire*, Exchanger.exchange, Object.wait, etc.).
 *   R3 (observer_strictly_read_only): Scans EVERY .class file in the observer artifact across ALL packages (no package
 *      bypass!) against an EXPLICIT STRICT READ-ONLY ALLOWLIST across InvokeInstruction, MethodRef/InterfaceMethodRef,
 *      MethodHandleEntry, and InvokeDynamicInstruction bootstrap DirectMethodHandleDescs (catching World::setTime),
 *      plus bans PUTFIELD/PUTSTATIC and REF_putField/REF_putStatic on host fields.
 *   R4 (executor_observer_decoupled): Full descriptor, annotation, method-handle, and instruction scan in
 *      phase0b-executor for ANY reference to io/hotcoco/verify/observer/*.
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

    private static final Set<String> FORBIDDEN_BLOCKING_FALLBACK = Set.of(
        "java/lang/Thread#sleep",
        "java/lang/Thread#join",
        "java/lang/Object#wait",
        "java/util/concurrent/Future#get",
        "java/util/concurrent/FutureTask#get",
        "java/util/concurrent/CompletableFuture#get",
        "java/util/concurrent/CompletableFuture#join",
        "java/util/concurrent/CountDownLatch#await",
        "java/util/concurrent/CyclicBarrier#await",
        "java/util/concurrent/Semaphore#acquire",
        "java/util/concurrent/Semaphore#acquireUninterruptibly",
        "java/util/concurrent/BlockingQueue#take",
        "java/util/concurrent/BlockingQueue#put",
        "java/util/concurrent/LinkedBlockingQueue#take",
        "java/util/concurrent/LinkedBlockingQueue#put",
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
     * Any other method call or method handle into org/bukkit/*, net/minecraft/*, io/papermc/*, ca/spottedleaf/* is REJECTED.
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
        "net/minecraft/world/level/block/entity/TestBlockEntity#getMode",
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

        final List<ClassModel> layer1Classes = loadClassModels(layer1Dirs);
        if (layer1Classes.isEmpty()) {
            throw new IllegalStateException("FAIL: No Layer 1 .class files found to audit!");
        }
        outcomes.add(auditForbiddenClassPrefixes("R1_layer1_zero_nms_bukkit", layer1Classes, FORBIDDEN_LAYER1_PREFIXES));
        outcomes.add(auditLayer1NoBlockingWait(layer1Classes));

        if (observerDir != null) {
            final List<ClassModel> obsClasses = loadClassModels(List.of(observerDir));
            if (obsClasses.isEmpty()) {
                throw new IllegalStateException("FAIL: No observer .class files found!");
            }
            outcomes.add(auditObserverReadOnlyAllowlist(obsClasses));
        }

        if (executorDir != null) {
            final List<ClassModel> execClasses = loadClassModels(List.of(executorDir));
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

    /**
     * Loads every .class file from any combination of class output directories and packaged .jar/.zip artifacts.
     */
    private static List<ClassModel> loadClassModels(final List<Path> inputs) throws IOException {
        final List<ClassModel> out = new ArrayList<>();
        final ClassFile cf = ClassFile.of();
        for (final Path input : inputs) {
            if (Files.isDirectory(input)) {
                try (Stream<Path> walk = Files.walk(input)) {
                    final List<Path> files = walk.filter(p -> p.toString().endsWith(".class")).sorted().toList();
                    for (final Path p : files) {
                        out.add(cf.parse(p));
                    }
                }
            } else if (Files.isRegularFile(input)
                && (input.toString().endsWith(".jar") || input.toString().endsWith(".zip"))) {
                try (JarFile jar = new JarFile(input.toFile())) {
                    final List<JarEntry> entries = jar.stream()
                        .filter(e -> !e.isDirectory() && e.getName().endsWith(".class"))
                        .sorted(Comparator.comparing(JarEntry::getName))
                        .toList();
                    for (final JarEntry entry : entries) {
                        try (InputStream in = jar.getInputStream(entry)) {
                            out.add(cf.parse(in.readAllBytes()));
                        }
                    }
                }
            }
        }
        return out;
    }

    private static String internalNameFromDescriptor(final String desc) {
        if (desc.startsWith("L") && desc.endsWith(";")) {
            return desc.substring(1, desc.length() - 1);
        }
        return desc;
    }

    private static void extractAnnotations(final List<Annotation> annotations, final Set<String> refs) {
        for (final Annotation ann : annotations) {
            extractDescriptorClasses(ann.className().stringValue(), refs);
            for (final AnnotationElement elem : ann.elements()) {
                extractAnnotationValue(elem.value(), refs);
            }
        }
    }

    private static void extractTypeAnnotations(final List<TypeAnnotation> typeAnnotations, final Set<String> refs) {
        for (final TypeAnnotation ta : typeAnnotations) {
            extractAnnotations(List.of(ta.annotation()), refs);
        }
    }

    private static void extractAnnotationValue(final AnnotationValue val, final Set<String> refs) {
        if (val instanceof AnnotationValue.OfClass ofClass) {
            extractDescriptorClasses(ofClass.className().stringValue(), refs);
        } else if (val instanceof AnnotationValue.OfEnum ofEnum) {
            extractDescriptorClasses(ofEnum.className().stringValue(), refs);
        } else if (val instanceof AnnotationValue.OfAnnotation ofAnn) {
            extractAnnotations(List.of(ofAnn.annotation()), refs);
        } else if (val instanceof AnnotationValue.OfArray ofArr) {
            for (final AnnotationValue item : ofArr.values()) {
                extractAnnotationValue(item, refs);
            }
        }
    }

    /**
     * Collects EVERY internal class name referenced anywhere in a .class file:
     * constant pool entries (ClassEntry, MemberRefEntry, NameAndTypeEntry, MethodHandleEntry),
     * superclass, interfaces, record components, field/method descriptors & generic signatures,
     * ALL visible/invisible/type/parameter/default annotations, and bytecode instructions (incl. InvokeDynamic).
     */
    private static Set<String> extractAllReferencedClasses(final ClassModel cm) {
        final Set<String> refs = new LinkedHashSet<>();

        cm.superclass().ifPresent(s -> refs.add(s.asInternalName()));
        for (final ClassEntry iface : cm.interfaces()) {
            refs.add(iface.asInternalName());
        }
        cm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));
        cm.findAttribute(Attributes.runtimeVisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
        cm.findAttribute(Attributes.runtimeInvisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
        cm.findAttribute(Attributes.runtimeVisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
        cm.findAttribute(Attributes.runtimeInvisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
        cm.findAttribute(Attributes.record()).ifPresent(rec -> {
            for (final RecordComponentInfo rci : rec.components()) {
                extractDescriptorClasses(rci.descriptor().stringValue(), refs);
                rci.findAttribute(Attributes.signature()).ifPresent(s -> extractDescriptorClasses(s.signature().stringValue(), refs));
                rci.findAttribute(Attributes.runtimeVisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
                rci.findAttribute(Attributes.runtimeInvisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
                rci.findAttribute(Attributes.runtimeVisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
                rci.findAttribute(Attributes.runtimeInvisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
            }
        });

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
            } else if (entry instanceof MethodHandleEntry mhe) {
                final MemberRefEntry ref = mhe.reference();
                refs.add(ref.owner().asInternalName());
                extractDescriptorClasses(ref.type().stringValue(), refs);
            }
        }

        for (final FieldModel fm : cm.fields()) {
            extractDescriptorClasses(fm.fieldType().stringValue(), refs);
            fm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));
            fm.findAttribute(Attributes.runtimeVisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
            fm.findAttribute(Attributes.runtimeInvisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
            fm.findAttribute(Attributes.runtimeVisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
            fm.findAttribute(Attributes.runtimeInvisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
        }

        for (final MethodModel mm : cm.methods()) {
            extractDescriptorClasses(mm.methodType().stringValue(), refs);
            mm.findAttribute(Attributes.signature()).ifPresent(sig -> extractDescriptorClasses(sig.signature().stringValue(), refs));
            mm.findAttribute(Attributes.exceptions()).ifPresent(ex -> {
                for (final ClassEntry ce : ex.exceptions()) {
                    refs.add(ce.asInternalName());
                }
            });
            mm.findAttribute(Attributes.runtimeVisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
            mm.findAttribute(Attributes.runtimeInvisibleAnnotations()).ifPresent(a -> extractAnnotations(a.annotations(), refs));
            mm.findAttribute(Attributes.runtimeVisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
            mm.findAttribute(Attributes.runtimeInvisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
            mm.findAttribute(Attributes.runtimeVisibleParameterAnnotations()).ifPresent(pa -> {
                for (final List<Annotation> list : pa.parameterAnnotations()) {
                    extractAnnotations(list, refs);
                }
            });
            mm.findAttribute(Attributes.runtimeInvisibleParameterAnnotations()).ifPresent(pa -> {
                for (final List<Annotation> list : pa.parameterAnnotations()) {
                    extractAnnotations(list, refs);
                }
            });
            mm.findAttribute(Attributes.annotationDefault()).ifPresent(ad -> extractAnnotationValue(ad.defaultValue(), refs));
            mm.code().ifPresent(code -> {
                code.findAttribute(Attributes.runtimeVisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
                code.findAttribute(Attributes.runtimeInvisibleTypeAnnotations()).ifPresent(a -> extractTypeAnnotations(a.annotations(), refs));
                code.findAttribute(Attributes.localVariableTable()).ifPresent(lvt -> {
                    for (final var lv : lvt.localVariables()) {
                        extractDescriptorClasses(lv.type().stringValue(), refs);
                    }
                });
                code.findAttribute(Attributes.localVariableTypeTable()).ifPresent(lvtt -> {
                    for (final var lv : lvtt.localVariableTypes()) {
                        extractDescriptorClasses(lv.signature().stringValue(), refs);
                    }
                });
                for (final CodeElement el : code) {
                    if (el instanceof InvokeInstruction inv) {
                        refs.add(inv.owner().asInternalName());
                        extractDescriptorClasses(inv.type().stringValue(), refs);
                    } else if (el instanceof FieldInstruction fi) {
                        refs.add(fi.owner().asInternalName());
                        extractDescriptorClasses(fi.type().stringValue(), refs);
                    } else if (el instanceof TypeCheckInstruction tci) {
                        refs.add(tci.type().asInternalName());
                    } else if (el instanceof InvokeDynamicInstruction idi) {
                        extractDescriptorClasses(idi.type().stringValue(), refs);
                        for (final ConstantDesc arg : idi.bootstrapArgs()) {
                            if (arg instanceof DirectMethodHandleDesc dmh) {
                                refs.add(internalNameFromDescriptor(dmh.owner().descriptorString()));
                                extractDescriptorClasses(dmh.lookupDescriptor(), refs);
                            }
                        }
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
        final List<ClassModel> classes,
        final List<String> forbiddenPrefixes
    ) {
        final List<String> violations = new ArrayList<>();
        for (final ClassModel cm : classes) {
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

    /**
     * Hierarchy-aware blocking API detector for JDK concurrency primitives (catches both interfaces
     * AND concrete subtypes like FutureTask.get, LinkedBlockingQueue.take, ForkJoinTask.join, etc.).
     */
    private static boolean isForbiddenBlockingCall(final String internalOwner, final String methodName, final String methodDesc) {
        final String sig = internalOwner + "#" + methodName;
        if (FORBIDDEN_BLOCKING_FALLBACK.contains(sig)) {
            return true;
        }
        if ("wait".equals(methodName) && (methodDesc.startsWith("()") || methodDesc.startsWith("(J)") || methodDesc.startsWith("(JI)"))) {
            return true;
        }
        if (internalOwner.startsWith("java/")) {
            try {
                final Class<?> cls = Class.forName(internalOwner.replace('/', '.'), false, L1ArchitectureAudit.class.getClassLoader());
                if (Future.class.isAssignableFrom(cls) && ("get".equals(methodName) || "join".equals(methodName))) {
                    return true;
                }
                if (BlockingQueue.class.isAssignableFrom(cls)) {
                    if ("take".equals(methodName) || "put".equals(methodName)
                        || "takeFirst".equals(methodName) || "takeLast".equals(methodName)
                        || "putFirst".equals(methodName) || "putLast".equals(methodName)) {
                        return true;
                    }
                    // Blocking timed poll(long, TimeUnit) or offer(E, long, TimeUnit)
                    if (("poll".equals(methodName) || "offer".equals(methodName))
                        && methodDesc.contains("Ljava/util/concurrent/TimeUnit;")) {
                        return true;
                    }
                }
                if (Thread.class.isAssignableFrom(cls) && ("sleep".equals(methodName) || "join".equals(methodName))) {
                    return true;
                }
                if (Condition.class.isAssignableFrom(cls) && methodName.startsWith("await")) {
                    return true;
                }
                if (CountDownLatch.class.isAssignableFrom(cls) && "await".equals(methodName)) {
                    return true;
                }
                if (CyclicBarrier.class.isAssignableFrom(cls) && "await".equals(methodName)) {
                    return true;
                }
                if (Phaser.class.isAssignableFrom(cls) && methodName.startsWith("await")) {
                    return true;
                }
                if (Semaphore.class.isAssignableFrom(cls) && methodName.startsWith("acquire")) {
                    return true;
                }
                if (Exchanger.class.isAssignableFrom(cls) && "exchange".equals(methodName)) {
                    return true;
                }
                if (LockSupport.class.isAssignableFrom(cls) && methodName.startsWith("park")) {
                    return true;
                }
            } catch (final Throwable ignored) {
                // Non-JDK or unloadable class falls back to explicit name set above
            }
        }
        return false;
    }

    private static RuleOutcome auditLayer1NoBlockingWait(final List<ClassModel> classes) {
        final List<String> violations = new ArrayList<>();
        for (final ClassModel cm : classes) {
            final String ownerName = cm.thisClass().asInternalName();
            final Set<String> seenCalls = new LinkedHashSet<>();

            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof MethodRefEntry || entry instanceof InterfaceMethodRefEntry) {
                    final MemberRefEntry mre = (MemberRefEntry) entry;
                    if (isForbiddenBlockingCall(mre.owner().asInternalName(), mre.name().stringValue(), mre.type().stringValue())) {
                        seenCalls.add(mre.owner().asInternalName() + "#" + mre.name().stringValue());
                    }
                } else if (entry instanceof MethodHandleEntry mhe) {
                    final MemberRefEntry ref = mhe.reference();
                    if (isForbiddenBlockingCall(ref.owner().asInternalName(), ref.name().stringValue(), ref.type().stringValue())) {
                        seenCalls.add(ref.owner().asInternalName() + "#" + ref.name().stringValue());
                    }
                }
            }

            for (final MethodModel mm : cm.methods()) {
                mm.code().ifPresent(code -> {
                    for (final CodeElement el : code) {
                        if (el instanceof InvokeInstruction inv) {
                            if (isForbiddenBlockingCall(inv.owner().asInternalName(), inv.name().stringValue(), inv.type().stringValue())) {
                                seenCalls.add(inv.owner().asInternalName() + "#" + inv.name().stringValue());
                            }
                        } else if (el instanceof InvokeDynamicInstruction idi) {
                            for (final ConstantDesc arg : idi.bootstrapArgs()) {
                                if (arg instanceof DirectMethodHandleDesc dmh) {
                                    final String targetOwner = internalNameFromDescriptor(dmh.owner().descriptorString());
                                    if (isForbiddenBlockingCall(targetOwner, dmh.methodName(), dmh.lookupDescriptor())) {
                                        seenCalls.add(targetOwner + "#" + dmh.methodName());
                                    }
                                }
                            }
                        }
                    }
                });
            }

            for (final String sig : seenCalls) {
                violations.add(ownerName + " calls forbidden blocking API " + sig);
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

    private static boolean isFieldPutHandleKind(final int kind) {
        // JVM JVMS §4.4.8: 3 = REF_putField, 4 = REF_putStatic
        return kind == 3 || kind == 4;
    }

    private static boolean isMethodInvokeHandleKind(final int kind) {
        // JVM JVMS §4.4.8: 5..9 = invokeVirtual, invokeStatic, invokeSpecial, newInvokeSpecial, invokeInterface
        return kind >= 5 && kind <= 9;
    }

    /**
     * Audits EVERY .class file in the observer artifact across ALL packages (zero package filter!).
     * Enforces strict read-only allowlist across direct invocations, constant-pool method refs,
     * MethodHandleEntries, and InvokeDynamicInstruction bootstrap method handles (catching World::setTime).
     */
    private static RuleOutcome auditObserverReadOnlyAllowlist(final List<ClassModel> classes) {
        final List<String> violations = new ArrayList<>();
        final int scanned = classes.size();
        for (final ClassModel cm : classes) {
            final String ownerName = cm.thisClass().asInternalName();
            final Set<String> classViolations = new LinkedHashSet<>();

            for (final PoolEntry entry : cm.constantPool()) {
                if (entry instanceof MethodRefEntry || entry instanceof InterfaceMethodRefEntry) {
                    final MemberRefEntry mre = (MemberRefEntry) entry;
                    final String targetOwner = mre.owner().asInternalName();
                    final String sig = targetOwner + "#" + mre.name().stringValue();
                    if (isHostPackage(targetOwner) && !ALLOWED_OBSERVER_HOST_CALLS.contains(sig)) {
                        classViolations.add(ownerName + " calls non-allowlisted host API " + sig);
                    }
                } else if (entry instanceof MethodHandleEntry mhe) {
                    final MemberRefEntry ref = mhe.reference();
                    final String targetOwner = ref.owner().asInternalName();
                    final String sig = targetOwner + "#" + ref.name().stringValue();
                    final int kind = mhe.kind();
                    if (isHostPackage(targetOwner)) {
                        if (isFieldPutHandleKind(kind)) {
                            classViolations.add(ownerName + " writes host field via MethodHandle " + sig);
                        } else if (isMethodInvokeHandleKind(kind) && !ALLOWED_OBSERVER_HOST_CALLS.contains(sig)) {
                            classViolations.add(ownerName + " references non-allowlisted host API via MethodHandle " + sig);
                        }
                    }
                }
            }

            for (final MethodModel mm : cm.methods()) {
                mm.code().ifPresent(code -> {
                    for (final CodeElement el : code) {
                        if (el instanceof InvokeInstruction inv) {
                            final String targetOwner = inv.owner().asInternalName();
                            final String sig = targetOwner + "#" + inv.name().stringValue();
                            if (isHostPackage(targetOwner) && !ALLOWED_OBSERVER_HOST_CALLS.contains(sig)) {
                                classViolations.add(ownerName + " calls non-allowlisted host API " + sig);
                            }
                        } else if (el instanceof FieldInstruction fi) {
                            final String targetOwner = fi.owner().asInternalName();
                            final String op = fi.opcode().name();
                            if (isHostPackage(targetOwner) && (op.startsWith("PUTFIELD") || op.startsWith("PUTSTATIC"))) {
                                classViolations.add(ownerName + " writes host field " + targetOwner + "#" + fi.name().stringValue());
                            }
                        } else if (el instanceof InvokeDynamicInstruction idi) {
                            for (final ConstantDesc arg : idi.bootstrapArgs()) {
                                if (arg instanceof DirectMethodHandleDesc dmh) {
                                    final String targetOwner = internalNameFromDescriptor(dmh.owner().descriptorString());
                                    final String sig = targetOwner + "#" + dmh.methodName();
                                    if (isHostPackage(targetOwner)) {
                                        final int kind = dmh.refKind();
                                        if (isFieldPutHandleKind(kind)) {
                                            classViolations.add(ownerName + " writes host field via InvokeDynamic " + sig);
                                        } else if (isMethodInvokeHandleKind(kind) && !ALLOWED_OBSERVER_HOST_CALLS.contains(sig)) {
                                            classViolations.add(ownerName + " calls non-allowlisted host API via InvokeDynamic " + sig);
                                        }
                                    }
                                }
                            }
                        }
                    }
                });
            }
            violations.addAll(classViolations);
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
        sb.append("  \"auditor\": \"L1ArchitectureAudit (JDK 25 java.lang.classfile full-descriptor, annotation, MethodHandle/InvokeDynamic & all-package read-only-allowlist scanner)\",\n");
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

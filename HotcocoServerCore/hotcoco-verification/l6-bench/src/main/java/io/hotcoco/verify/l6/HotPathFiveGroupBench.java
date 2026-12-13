package io.hotcoco.verify.l6;

import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.function.BiFunction;
import org.openjdk.jmh.annotations.Benchmark;
import org.openjdk.jmh.annotations.BenchmarkMode;
import org.openjdk.jmh.annotations.Fork;
import org.openjdk.jmh.annotations.Level;
import org.openjdk.jmh.annotations.Measurement;
import org.openjdk.jmh.annotations.Mode;
import org.openjdk.jmh.annotations.OutputTimeUnit;
import org.openjdk.jmh.annotations.Scope;
import org.openjdk.jmh.annotations.Setup;
import org.openjdk.jmh.annotations.State;
import org.openjdk.jmh.annotations.Warmup;

/**
 * Phase 0C L6 Standardized 5-Group Hot-Path JMH Benchmark (docs/04 §3.2).
 *
 * <p>All 5 groups execute the exact same deterministic redstone-neighbor decay & XOR-checksum
 * workload on the same fixed input arrays and MUST produce identical 64-bit checksums:
 * <ul>
 *   <li>G1 (g1RawHost): Inline host primitive loop on packed coordinates + flat int[]</li>
 *   <li>G2 (g2StaticDirect): Layer 1 pure-Java static direct helper (no virtual dispatch)</li>
 *   <li>G3 (g3MonomorphicSpi): Single-implementation SPI interface (monomorphic CHA/inline)</li>
 *   <li>G4 (g4MegamorphicSpi): 4-implementation SPI interface (defeats bimorphic inline cache)</li>
 *   <li>G5 (g5BoxingAntipattern): Negative control with HashMap&lt;Long,Integer&gt; boxing,
 *       capturing lambda, and per-neighbor int[4] snapshot allocation (MUST allocate &gt; 0 B/op)</li>
 * </ul>
 */
@BenchmarkMode(Mode.AverageTime)
@OutputTimeUnit(TimeUnit.NANOSECONDS)
@Warmup(iterations = 3, time = 400, timeUnit = TimeUnit.MILLISECONDS)
@Measurement(iterations = 5, time = 500, timeUnit = TimeUnit.MILLISECONDS)
@Fork(value = 3)
public class HotPathFiveGroupBench {

    public static final int GRID_SIZE = 1024;
    public static final long INPUT_SEED = 0x2620C0C0CAFEBABEL;

    /** Layer 1 pure-Java SPI contract for redstone neighbor signal decay. */
    public interface RedstoneDecayRule {
        int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower);
    }

    /** Single concrete implementation used exclusively in G3 (monomorphic JVM fork). */
    public static final class VanillaDecayRule implements RedstoneDecayRule {
        @Override
        public int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower) {
            return staticComputeNeighborSignal(packedPos, n0, n1, n2, n3, selfPower);
        }
    }

    /** 4 distinct mathematically identical implementations to defeat C2 bimorphic IC in G4. */
    public static final class MegaRuleA implements RedstoneDecayRule {
        @Override
        public int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower) {
            int max = Math.max(Math.max(n0, n1), Math.max(n2, n3));
            int decayed = max > 0 ? max - 1 : 0;
            return Math.max(selfPower, decayed) ^ (int) ((packedPos ^ (packedPos >>> 32)) & 0xF);
        }
    }

    public static final class MegaRuleB implements RedstoneDecayRule {
        @Override
        public int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower) {
            int a = n0 >= n1 ? n0 : n1;
            int b = n2 >= n3 ? n2 : n3;
            int max = a >= b ? a : b;
            int decayed = max > 0 ? max - 1 : 0;
            int salt = (int) ((packedPos ^ (packedPos >>> 32)) & 0xF);
            return (selfPower >= decayed ? selfPower : decayed) ^ salt;
        }
    }

    public static final class MegaRuleC implements RedstoneDecayRule {
        @Override
        public int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower) {
            int max = n0;
            if (n1 > max) max = n1;
            if (n2 > max) max = n2;
            if (n3 > max) max = n3;
            int decayed = max > 0 ? max - 1 : 0;
            int base = decayed > selfPower ? decayed : selfPower;
            return base ^ (int) ((packedPos ^ (packedPos >>> 32)) & 0xF);
        }
    }

    public static final class MegaRuleD implements RedstoneDecayRule {
        @Override
        public int computeNeighborSignal(long packedPos, int n0, int n1, int n2, int n3, int selfPower) {
            int max = Math.max(Math.max(n3, n2), Math.max(n1, n0));
            int decayed = Math.max(0, max - 1);
            return Math.max(decayed, selfPower) ^ (int) ((packedPos ^ (packedPos >>> 32)) & 0xF);
        }
    }

    /** G2 Layer 1 static helper (identical math to G1/G3/G4/G5). */
    public static int staticComputeNeighborSignal(
        long packedPos, int n0, int n1, int n2, int n3, int selfPower
    ) {
        int max = Math.max(Math.max(n0, n1), Math.max(n2, n3));
        int decayed = max > 0 ? max - 1 : 0;
        return Math.max(selfPower, decayed) ^ (int) ((packedPos ^ (packedPos >>> 32)) & 0xF);
    }

    @State(Scope.Thread)
    public static class BaseInputState {
        long[] packedPositions;
        int[] signals;
        int[] selfPowers;

        @Setup(Level.Trial)
        public void initBase() {
            packedPositions = new long[GRID_SIZE];
            signals = new int[GRID_SIZE];
            selfPowers = new int[GRID_SIZE];
            long s = INPUT_SEED;
            for (int i = 0; i < GRID_SIZE; i++) {
                s = splitMix64(s);
                int x = (int) (s & 0x3FF);
                int y = 64 + (int) ((s >>> 10) & 0x3F);
                int z = (int) ((s >>> 16) & 0x3FF);
                packedPositions[i] = packBlockPos(x, y, z);
                signals[i] = (int) ((s >>> 28) & 0xF);
                selfPowers[i] = (int) ((s >>> 36) & 0x7);
            }
        }
    }

    @State(Scope.Thread)
    public static class MonomorphicSpiState {
        RedstoneDecayRule rule;

        @Setup(Level.Trial)
        public void init() {
            // ONLY VanillaDecayRule is instantiated in G3's forked JVM -> true monomorphic CHA
            rule = new VanillaDecayRule();
        }
    }

    @State(Scope.Thread)
    public static class MegamorphicSpiState {
        RedstoneDecayRule[] rules;

        @Setup(Level.Trial)
        public void init() {
            rules = new RedstoneDecayRule[] {
                new MegaRuleA(),
                new MegaRuleB(),
                new MegaRuleC(),
                new MegaRuleD()
            };
        }
    }

    @Benchmark
    public long g1RawHost(BaseInputState st) {
        long[] pos = st.packedPositions;
        int[] sig = st.signals;
        int[] self = st.selfPowers;
        int mask = GRID_SIZE - 1;
        long checksum = 0L;
        for (int i = 0; i < GRID_SIZE; i++) {
            int n0 = sig[(i - 1) & mask];
            int n1 = sig[(i + 1) & mask];
            int n2 = sig[(i - 32) & mask];
            int n3 = sig[(i + 32) & mask];
            int max = Math.max(Math.max(n0, n1), Math.max(n2, n3));
            int decayed = max > 0 ? max - 1 : 0;
            long p = pos[i];
            int out = Math.max(self[i], decayed) ^ (int) ((p ^ (p >>> 32)) & 0xF);
            checksum = checksum * 31L + out;
        }
        return checksum;
    }

    @Benchmark
    public long g2StaticDirect(BaseInputState st) {
        long[] pos = st.packedPositions;
        int[] sig = st.signals;
        int[] self = st.selfPowers;
        int mask = GRID_SIZE - 1;
        long checksum = 0L;
        for (int i = 0; i < GRID_SIZE; i++) {
            int out = staticComputeNeighborSignal(
                pos[i],
                sig[(i - 1) & mask],
                sig[(i + 1) & mask],
                sig[(i - 32) & mask],
                sig[(i + 32) & mask],
                self[i]
            );
            checksum = checksum * 31L + out;
        }
        return checksum;
    }

    @Benchmark
    public long g3MonomorphicSpi(BaseInputState st, MonomorphicSpiState spi) {
        long[] pos = st.packedPositions;
        int[] sig = st.signals;
        int[] self = st.selfPowers;
        RedstoneDecayRule rule = spi.rule;
        int mask = GRID_SIZE - 1;
        long checksum = 0L;
        for (int i = 0; i < GRID_SIZE; i++) {
            int out = rule.computeNeighborSignal(
                pos[i],
                sig[(i - 1) & mask],
                sig[(i + 1) & mask],
                sig[(i - 32) & mask],
                sig[(i + 32) & mask],
                self[i]
            );
            checksum = checksum * 31L + out;
        }
        return checksum;
    }

    @Benchmark
    public long g4MegamorphicSpi(BaseInputState st, MegamorphicSpiState spi) {
        long[] pos = st.packedPositions;
        int[] sig = st.signals;
        int[] self = st.selfPowers;
        RedstoneDecayRule[] rules = spi.rules;
        int mask = GRID_SIZE - 1;
        long checksum = 0L;
        for (int i = 0; i < GRID_SIZE; i++) {
            RedstoneDecayRule rule = rules[i & 3];
            int out = rule.computeNeighborSignal(
                pos[i],
                sig[(i - 1) & mask],
                sig[(i + 1) & mask],
                sig[(i - 32) & mask],
                sig[(i + 32) & mask],
                self[i]
            );
            checksum = checksum * 31L + out;
        }
        return checksum;
    }

    @Benchmark
    public long g5BoxingAntipattern(BaseInputState st) {
        // Deliberate negative control banned by docs/04 §3.2:
        // HashMap<Long, Integer> boxing + per-neighbor snapshot int[4] + capturing lambda
        long[] pos = st.packedPositions;
        int[] sig = st.signals;
        int[] self = st.selfPowers;
        int mask = GRID_SIZE - 1;
        Map<Long, Integer> boxedOut = new HashMap<>(GRID_SIZE * 2);
        long checksum = 0L;
        for (int i = 0; i < GRID_SIZE; i++) {
            final int selfPower = self[i];
            int[] neighborSnap = new int[] {
                sig[(i - 1) & mask],
                sig[(i + 1) & mask],
                sig[(i - 32) & mask],
                sig[(i + 32) & mask]
            };
            BiFunction<Long, int[], Integer> capturingCalc = (boxedPos, snap) -> {
                int max = Math.max(Math.max(snap[0], snap[1]), Math.max(snap[2], snap[3]));
                int decayed = max > 0 ? max - 1 : 0;
                long p = boxedPos;
                return Math.max(selfPower, decayed) ^ (int) ((p ^ (p >>> 32)) & 0xF);
            };
            Long key = pos[i];
            Integer res = capturingCalc.apply(key, neighborSnap);
            boxedOut.put(key, res);
            checksum = checksum * 31L + boxedOut.get(key);
        }
        return checksum;
    }

    private static long packBlockPos(int x, int y, int z) {
        return (((long) x & 0x3FFFFFFL) << 38)
            | (((long) z & 0x3FFFFFFL) << 12)
            | ((long) y & 0xFFFL);
    }

    private static long splitMix64(long z) {
        z += 0x9E3779B97F4A7C15L;
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    /** Preflight CLI: verify all 5 groups produce the exact same deterministic checksum. */
    public static void main(String[] args) {
        HotPathFiveGroupBench bench = new HotPathFiveGroupBench();
        BaseInputState base = new BaseInputState();
        base.initBase();
        MonomorphicSpiState mono = new MonomorphicSpiState();
        mono.init();
        MegamorphicSpiState mega = new MegamorphicSpiState();
        mega.init();

        long c1 = bench.g1RawHost(base);
        long c2 = bench.g2StaticDirect(base);
        long c3 = bench.g3MonomorphicSpi(base, mono);
        long c4 = bench.g4MegamorphicSpi(base, mega);
        long c5 = bench.g5BoxingAntipattern(base);

        boolean equal = (c1 == c2 && c2 == c3 && c3 == c4 && c4 == c5);
        System.out.printf(
            "{\"g1RawHost\":%d,\"g2StaticDirect\":%d,\"g3MonomorphicSpi\":%d,\"g4MegamorphicSpi\":%d,\"g5BoxingAntipattern\":%d,\"all_equal\":%s}%n",
            c1, c2, c3, c4, c5, equal
        );
        if (!equal) {
            System.exit(1);
        }
    }
}

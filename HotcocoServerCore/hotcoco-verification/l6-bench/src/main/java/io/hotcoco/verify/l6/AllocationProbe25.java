package io.hotcoco.verify.l6;

import com.sun.management.ThreadMXBean;
import java.lang.management.ManagementFactory;
import java.lang.management.RuntimeMXBean;
import java.util.List;
import java.util.Locale;

/**
 * Phase 0C L6 OpenJDK 25 Compact Object Headers (JEP 519) Allocation Probe.
 *
 * <p>Replicates the exact single-object allocation measurement methodology from docs/04 §3.1:
 * 5 warmup rounds, 100,000 objects per group across 3 measured rounds, subtracting exact
 * backing-array allocation overhead. Run separately under -XX:-UseCompactObjectHeaders and
 * -XX:+UseCompactObjectHeaders.
 *
 * <p>Scope disclaimer: Measures per-object allocation size ONLY; MUST NOT be extrapolated to
 * whole-server resident heap, GC pause, or TPS percentages.
 */
public final class AllocationProbe25 {

    private static final int WARMUP_ROUNDS = 5;
    private static final int MEASURED_ROUNDS = 3;
    private static final int OBJECTS_PER_ROUND = 100_000;

    // Volatile sink prevents C2 escape analysis scalar replacement.
    private static volatile Object[] blackholeSink;

    /** Exact field layout of net.minecraft.core.BlockPos / Vec3i (3 x int). */
    public static final class BlockPosShape {
        public final int x;
        public final int y;
        public final int z;

        public BlockPosShape(int x, int y, int z) {
            this.x = x;
            this.y = y;
            this.z = z;
        }
    }

    /** Exact field layout of net.minecraft.world.phys.Vec3 (3 x double). */
    public static final class Vec3Shape {
        public final double x;
        public final double y;
        public final double z;

        public Vec3Shape(double x, double y, double z) {
            this.x = x;
            this.y = y;
            this.z = z;
        }
    }

    private AllocationProbe25() {}

    public static void main(String[] args) {
        ThreadMXBean tmx = (ThreadMXBean) ManagementFactory.getThreadMXBean();
        if (!tmx.isThreadAllocatedMemorySupported()) {
            throw new IllegalStateException("ThreadAllocatedMemory not supported on this JVM");
        }
        tmx.setThreadAllocatedMemoryEnabled(true);

        RuntimeMXBean rmx = ManagementFactory.getRuntimeMXBean();
        List<String> inputArgs = rmx.getInputArguments();
        boolean cohFlagPresent = inputArgs.contains("-XX:+UseCompactObjectHeaders");
        boolean cohDisabledFlag = inputArgs.contains("-XX:-UseCompactObjectHeaders");

        for (int w = 0; w < WARMUP_ROUNDS; w++) {
            measureArrayOverhead(tmx);
            measureBlockPos(tmx);
            measureVec3(tmx);
        }

        double[] blockPosB = new double[MEASURED_ROUNDS];
        double[] vec3B = new double[MEASURED_ROUNDS];
        for (int r = 0; r < MEASURED_ROUNDS; r++) {
            long arrBytes = measureArrayOverhead(tmx);
            long bpTotal = measureBlockPos(tmx);
            long v3Total = measureVec3(tmx);
            blockPosB[r] = (double) (bpTotal - arrBytes) / OBJECTS_PER_ROUND;
            vec3B[r] = (double) (v3Total - arrBytes) / OBJECTS_PER_ROUND;
        }

        double bpAvg = avg(blockPosB);
        double v3Avg = avg(vec3B);

        System.out.printf(
            Locale.ROOT,
            "{\"jdk_version\":\"%s\",\"jvm_args\":%s,\"compact_object_headers_enabled\":%s,"
                + "\"warmup_rounds\":%d,\"measured_rounds\":%d,\"objects_per_round\":%d,"
                + "\"block_pos_bytes_per_obj\":[%.3f,%.3f,%.3f],\"block_pos_mean_bytes\":%.3f,"
                + "\"vec3_bytes_per_obj\":[%.3f,%.3f,%.3f],\"vec3_mean_bytes\":%.3f}%n",
            escape(System.getProperty("java.version")),
            jsonList(inputArgs),
            cohFlagPresent && !cohDisabledFlag,
            WARMUP_ROUNDS,
            MEASURED_ROUNDS,
            OBJECTS_PER_ROUND,
            blockPosB[0], blockPosB[1], blockPosB[2], bpAvg,
            vec3B[0], vec3B[1], vec3B[2], v3Avg
        );
    }

    private static long measureArrayOverhead(ThreadMXBean tmx) {
        long before = tmx.getCurrentThreadAllocatedBytes();
        Object[] arr = new Object[OBJECTS_PER_ROUND];
        long after = tmx.getCurrentThreadAllocatedBytes();
        blackholeSink = arr;
        return after - before;
    }

    private static long measureBlockPos(ThreadMXBean tmx) {
        long before = tmx.getCurrentThreadAllocatedBytes();
        Object[] arr = new Object[OBJECTS_PER_ROUND];
        for (int i = 0; i < OBJECTS_PER_ROUND; i++) {
            arr[i] = new BlockPosShape(i, 64, i ^ 0x55);
        }
        long after = tmx.getCurrentThreadAllocatedBytes();
        blackholeSink = arr;
        return after - before;
    }

    private static long measureVec3(ThreadMXBean tmx) {
        long before = tmx.getCurrentThreadAllocatedBytes();
        Object[] arr = new Object[OBJECTS_PER_ROUND];
        for (int i = 0; i < OBJECTS_PER_ROUND; i++) {
            arr[i] = new Vec3Shape(i * 0.25, 64.5, (i ^ 0x55) * 0.125);
        }
        long after = tmx.getCurrentThreadAllocatedBytes();
        blackholeSink = arr;
        return after - before;
    }

    private static double avg(double[] v) {
        double s = 0.0;
        for (double x : v) {
            s += x;
        }
        return s / v.length;
    }

    private static String jsonList(List<String> items) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) sb.append(',');
            sb.append('"').append(escape(items.get(i))).append('"');
        }
        sb.append(']');
        return sb.toString();
    }

    private static String escape(String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}

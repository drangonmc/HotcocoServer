package io.hotcoco.verify.l6;

import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Phase 0C Pre-0D Baseline Probe against unmodified Baseline U (folia-26.2.jar).
 *
 * <p>Uses reflection (so compilation requires zero NMS compile-time deps) to invoke real
 * net.minecraft.world.ticks.LevelChunkTicks.offsetTicks(long) on unmodified Baseline U across
 * offsets {0, +7, -7} and all 7 TickPriority levels, plus same-tick HIGH vs NORMAL dequeue order.
 *
 * <p>Exits with code 2 when priority loss / dequeue inversion is observed (matching Astra's
 * TickHandoffProbe failure exit contract, proving F1 is NOT yet applied in Phase 0C!).
 * Exits with code 0 ONLY if zero priority changes and zero inversions occur (Phase 0D target).
 */
public final class OffsetTicksUnpatchedBaselineProbe {

    private OffsetTicksUnpatchedBaselineProbe() {}

    public static void main(String[] args) throws Exception {
        Class<?> blockPosCls = Class.forName("net.minecraft.core.BlockPos");
        Constructor<?> blockPosCtor = blockPosCls.getConstructor(int.class, int.class, int.class);

        Class<?> priorityCls = Class.forName("net.minecraft.world.ticks.TickPriority");
        Object[] allPriorities = priorityCls.getEnumConstants();

        Class<?> scheduledTickCls = Class.forName("net.minecraft.world.ticks.ScheduledTick");
        Constructor<?> scheduledTickCtor = scheduledTickCls.getConstructor(
            Object.class, blockPosCls, long.class, priorityCls, long.class);
        Method priorityGetter = scheduledTickCls.getMethod("priority");
        Method typeGetter = scheduledTickCls.getMethod("type");
        Method subTickOrderGetter = scheduledTickCls.getMethod("subTickOrder");

        Class<?> chunkTicksCls = Class.forName("net.minecraft.world.ticks.LevelChunkTicks");
        Constructor<?> chunkTicksCtor = chunkTicksCls.getConstructor();
        Method scheduleMethod = chunkTicksCls.getMethod("schedule", scheduledTickCls);
        Method offsetTicksMethod = chunkTicksCls.getMethod("offsetTicks", long.class);
        Method pollMethod = chunkTicksCls.getMethod("poll");

        Object highPriority = Enum.valueOf(asEnum(priorityCls), "HIGH");
        Object normalPriority = Enum.valueOf(asEnum(priorityCls), "NORMAL");

        long[] offsets = new long[] {0L, 7L, -7L};
        int totalPriorityChanges = 0;
        int totalOrderInversions = 0;
        List<String> caseJson = new ArrayList<>();

        for (long delta : offsets) {
            // Part 1: All 7 priorities preservation test
            Object ticks = chunkTicksCtor.newInstance();
            for (int i = 0; i < allPriorities.length; i++) {
                Object pos = blockPosCtor.newInstance(i, 64, 0);
                Object st = scheduledTickCtor.newInstance(
                    "P_" + allPriorities[i].toString(), pos, 100L + i, allPriorities[i], (long) (i + 1));
                scheduleMethod.invoke(ticks, st);
            }
            offsetTicksMethod.invoke(ticks, delta);

            int changed = 0;
            for (int i = 0; i < allPriorities.length; i++) {
                Object polled = pollMethod.invoke(ticks);
                String label = (String) typeGetter.invoke(polled);
                String expectedPrio = label.substring("P_".length());
                String actualPrio = priorityGetter.invoke(polled).toString();
                if (!expectedPrio.equals(actualPrio)) {
                    changed++;
                }
            }
            totalPriorityChanges += changed;

            // Part 2: Same-tick HIGH (subTickOrder=2) vs NORMAL (subTickOrder=1) budget=1 dequeue order
            Object orderTicks = chunkTicksCtor.newInstance();
            Object posNormal = blockPosCtor.newInstance(0, 64, 1);
            Object posHigh = blockPosCtor.newInstance(1, 64, 1);
            scheduleMethod.invoke(orderTicks,
                scheduledTickCtor.newInstance("NORMAL_FIRST_INSERTED", posNormal, 100L, normalPriority, 1L));
            scheduleMethod.invoke(orderTicks,
                scheduledTickCtor.newInstance("HIGH_SECOND_INSERTED", posHigh, 100L, highPriority, 2L));
            offsetTicksMethod.invoke(orderTicks, delta);

            Object firstOut = pollMethod.invoke(orderTicks);
            Object secondOut = pollMethod.invoke(orderTicks);
            String firstLabel = (String) typeGetter.invoke(firstOut);
            String secondLabel = (String) typeGetter.invoke(secondOut);
            long firstSub = (Long) subTickOrderGetter.invoke(firstOut);
            long secondSub = (Long) subTickOrderGetter.invoke(secondOut);
            boolean inverted = !"HIGH_SECOND_INSERTED".equals(firstLabel);
            if (inverted) {
                totalOrderInversions++;
            }

            caseJson.add(String.format(
                Locale.ROOT,
                "{\"offset\":%d,\"priority_levels_tested\":%d,\"priority_changes\":%d,"
                    + "\"budget1_first_out\":\"%s\",\"budget1_second_out\":\"%s\","
                    + "\"budget1_first_sub_tick_order\":%d,\"budget1_second_sub_tick_order\":%d,"
                    + "\"high_before_normal_inverted\":%s}",
                delta, allPriorities.length, changed, firstLabel, secondLabel, firstSub, secondSub, inverted
            ));
        }

        boolean defectObserved = (totalPriorityChanges > 0 || totalOrderInversions > 0);
        System.out.printf(
            Locale.ROOT,
            "{\"schema_version\":\"hotcoco.phase0c.offset_ticks_baseline.v1\","
                + "\"jdk_version\":\"%s\",\"total_priority_changes\":%d,"
                + "\"total_order_inversions\":%d,\"defect_reproduced\":%s,"
                + "\"expected_exit_code_on_unpatched_U\":2,\"cases\":[%s]}%n",
            System.getProperty("java.version"),
            totalPriorityChanges,
            totalOrderInversions,
            defectObserved,
            String.join(",", caseJson)
        );
        if (defectObserved) {
            System.exit(2);
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static Class<? extends Enum> asEnum(Class<?> cls) {
        return (Class<? extends Enum>) cls;
    }
}

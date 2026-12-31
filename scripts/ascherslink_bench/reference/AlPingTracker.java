package dev.alprobe;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

public class AlPingTracker {
    public static final Map<Integer, Long> SENT = new ConcurrentHashMap<Integer, Long>();
    public static final List<Long> RTTS_NS = new CopyOnWriteArrayList<Long>();
    public static volatile boolean running = false;
    public static volatile int sentCount = 0;
    public static volatile int transformHits = 0;

    public static void record(int id) {
        Long t0 = SENT.remove(Integer.valueOf(id));
        if (t0 != null) {
            RTTS_NS.add(System.nanoTime() - t0.longValue());
        }
    }

    public static void reset() {
        SENT.clear();
        RTTS_NS.clear();
        sentCount = 0;
    }

    public static String summary() {
        List<Long> copy = new ArrayList<Long>(RTTS_NS);
        Collections.sort(copy);
        int n = copy.size();
        StringBuilder sb = new StringBuilder();
        sb.append("sent=").append(sentCount).append(" recv=").append(n).append(" th=").append(transformHits);
        if (n > 0) {
            long sum = 0;
            for (Long v : copy) sum += v.longValue();
            double p50 = pct(copy, 0.50) / 1e6;
            double p95 = pct(copy, 0.95) / 1e6;
            double mean = sum / (double) n / 1e6;
            double max = copy.get(n - 1).doubleValue() / 1e6;
            sb.append(String.format(java.util.Locale.ROOT,
                    " p50=%.1f p95=%.1f mean=%.1f max=%.1f", p50, p95, mean, max));
        }
        return sb.toString();
    }

    private static long pct(List<Long> sorted, double p) {
        if (sorted.isEmpty()) return 0;
        int idx = (int) Math.ceil(p * sorted.size()) - 1;
        if (idx < 0) idx = 0;
        if (idx >= sorted.size()) idx = sorted.size() - 1;
        return sorted.get(idx).longValue();
    }
}

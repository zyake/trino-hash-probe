package io.trino.operator;

import io.trino.spi.Page;
import io.trino.spi.block.IntArrayBlock;
import io.trino.spi.type.TypeOperators;
import java.util.*;
import static io.trino.spi.type.IntegerType.INTEGER;

/** Paired lookup microbenchmark. Both implementations share the same strategy and input pages. */
public final class ProbePairs {
    static final int ROWS = 1 << 20;
    static final int PAGE = 8192;
    static final TypeOperators TYPES = new TypeOperators();
    static final FlatHashStrategyCompiler COMPILER = new FlatHashStrategyCompiler(TYPES, new NullSafeHashCompiler(TYPES));
    static volatile int[] sink;

    static Page page(int[] data) {
        return new Page(new IntArrayBlock(data.length, Optional.empty(), data));
    }

    static int[] ids(GroupByHash g, Page p) {
        Work<int[]> w = g.getGroupIds(p);
        if (!w.process()) {
            throw new AssertionError("unexpected yield");
        }
        return w.getResult();
    }

    static long run(GroupByHash g, Page[] pages) {
        long start = System.nanoTime();
        for (Page p : pages) {
            sink = ids(g, p);
        }
        return System.nanoTime() - start;
    }

    static void bench(String scenario, int groups, boolean ordered, int seed) {
        GroupByHash[] tables = {
            new FlatGroupByHash(List.of(INTEGER), false, groups, false, COMPILER, () -> true),
            new EarlyFlatGroupByHash(List.of(INTEGER), false, groups, false, COMPILER, () -> true)
        };
        for (int j = 0; j < groups; j+=PAGE) {
            int[] keys = new int[Math.min(PAGE,groups-j)];
            for (int i = 0; i < keys.length; i++) keys[i]=j+i;
            Page p = page(keys);
            for (GroupByHash t : tables) {
                if (!Arrays.equals(ids(t,p),keys)) throw new AssertionError("unexpected initial ID");
            }
        }
        Random rng = new Random(7471L + seed);
        Page[] pages = new Page[ROWS/PAGE];
        for (int j=0; j<pages.length; j++) {
            int[] keys = rng.ints(PAGE,0,groups).toArray();
            if (ordered) Arrays.sort(keys);
            pages[j] = page(keys);
            for (GroupByHash t : tables) {
                if (!Arrays.equals(ids(t,pages[j]),keys)) throw new AssertionError("lookup mismatch");
            }
        }
        List<Integer> order = new ArrayList<>();
        for (int i=0; i<24; i++) order.add(i%2);
        Collections.shuffle(order, rng);
        for (int r=-12; r<24; r++) {
            int first=r<0 ? (r & 1) : order.get(r);
            long[] ns = new long[2];
            ns[first]=run(tables[first],pages);
            ns[1-first]=run(tables[1-first],pages);
            if (r>=0) System.out.printf("%d,%s,%d,%d,%d,%d,%d,%d,%d%n",seed,scenario,groups,tables[0].getCapacity(),r,first,ROWS,ns[0],ns[1]);
        }
        for (GroupByHash t:tables) if (t.getGroupCount()!=groups) throw new AssertionError("unexpected insert");
    }

    public static void main(String[] args) {
        int seed = Integer.parseInt(args[0]);
        String[] scenarios={"small","dispersed","ordered","large"};
        if ((seed&1)!=0) Collections.reverse(Arrays.asList(scenarios));
        for (String s:scenarios) {
            int groups = switch(s) {
                case "small" -> 1024;
                case "large" -> 800000;
                default -> 100000;
            };
            bench(s,groups,s.equals("ordered"),seed);
        }
    }
}

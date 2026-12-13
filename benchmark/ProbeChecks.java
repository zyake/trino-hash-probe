package io.trino.operator;

import io.trino.spi.Page;
import io.trino.spi.block.Block;
import io.trino.spi.block.DictionaryBlock;
import io.trino.spi.block.IntArrayBlock;
import io.trino.spi.block.RunLengthEncodedBlock;
import io.trino.spi.type.Type;
import io.trino.spi.type.TypeOperators;
import java.util.*;

import static io.trino.spi.type.IntegerType.INTEGER;

/** Run against either jar. The reference assigns IDs in first-seen order. */
public final class ProbeChecks {
    static final TypeOperators TYPES = new TypeOperators();
    static final FlatHashStrategyCompiler COMPILER = new FlatHashStrategyCompiler(TYPES, new NullSafeHashCompiler(TYPES));
    static int rows, pages, yields, copies;

    static void check(boolean ok, String msg) {
        if (!ok) {
            throw new AssertionError(msg);
        }
    }

    static IntArrayBlock values(int... a) {
        return new IntArrayBlock(a.length, Optional.empty(), a);
    }

    static final class Case {
        final Map<List<Integer>, Integer> reference = new LinkedHashMap<>();
        GroupByHash table;
        boolean paused;
        Case(int cols, boolean cacheHash, boolean pause) {
            paused = pause;
            table = new FlatGroupByHash(Collections.<Type>nCopies(cols, INTEGER), cacheHash, 1, true, COMPILER, () -> {
                if (paused) {
                    paused = false;
                    return false;
                }
                return true;
            });
        }

        void round(boolean add, Block... blocks) {
            Page page = new Page(blocks);
            int n = page.getPositionCount();
            int[] expected = new int[n];
            for (int i = 0; i < n; i++) {
                List<Integer> k = new ArrayList<>(blocks.length);
                for (Block b : blocks) {
                    k.add(b.isNull(i) ? null : (int) INTEGER.getLong(b, i));
                }
                expected[i] = reference.computeIfAbsent(k, ignored -> reference.size());
            }
            if (add) {
                Work<?> a = table.addPage(page);
                while (!a.process()) {
                    check(++yields < 30, "no progress in addPage");
                }
                check(table.getGroupCount() == reference.size(), "addPage missed a group");
            }
            Work<int[]> work = table.getGroupIds(page);
            while (!work.process()) {
                check(++yields < 30, "no progress getting IDs");
            }
            int[] ids = work.getResult();
            check(Arrays.equals(ids, expected), "wrong group at index " + Arrays.mismatch(ids, expected) + " in page " + pages);
            check(table.getGroupCount() == reference.size(), "unexpected group count");
            pages++;
            rows += n;
        }
    }

    public static void main(String[] args) {
        Random random = new Random(8752);
        for (boolean cache : List.of(false, true)) {
            for (boolean add : List.of(false, true)) {
                Case c = new Case(1, cache, false);
                c.round(add, values());
                // In a 16-slot table these three keys have the same bucket and tag.
                c.round(add, values(3, 12, 9, 40, 13, 436, 26, 2889, 436, 9, 2889));
                c.round(add, values(0, -1, Integer.MIN_VALUE, Integer.MAX_VALUE, 0));
                c.round(add, new IntArrayBlock(6, Optional.of(new long[]{0b010101}), new int[]{4,9,4,23,-3,0}));
                c.round(add, values(99, 99, -91, 4, 10, 99).getRegion(2, 3));
                c.round(add, RunLengthEncodedBlock.create(values(-91), 2051));
                c.round(add, DictionaryBlock.create(8, values(-4, 9, -3), new int[]{1,0,2,2,1,0,1,2}));

                for (int cols : List.of(1, 2)) {
                    Case x = new Case(cols, cache, true);
                    for (int n : new int[]{1023,1024,1025,2048,2049,12289,65537,71,1}) {
                        Block[] bs = new Block[cols];
                        for (int k = 0; k < cols; k++) {
                            int[] data = new int[n];
                            long[] valid = new long[(n+63) >>> 6];
                            for (int j = 0; j < n; j++) {
                                data[j] = random.nextInt(50000) - 25000;
                                if (random.nextInt(13) != 0) {
                                    valid[j >>> 6] |= 1L << (j & 63);
                                }
                            }
                            bs[k] = new IntArrayBlock(n, Optional.of(valid), data);
                        }
                        x.round(add, bs);
                        if (n == 2049) {
                            x.table = x.table.copy();
                            copies++;
                        }
                        x.round(!add, bs);
                    }
                    x.table.startReleasingOutput();
                }
            }
        }
        check(yields == 8, "expected eight simulated memory denials");
        System.out.printf("OK %,d row-ID comparisons across %d pages, %d memory yields, %d copies%n", rows, pages, yields, copies);
    }
}

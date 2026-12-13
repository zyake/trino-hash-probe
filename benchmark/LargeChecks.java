package io.trino.operator;

import io.trino.spi.Page;
import io.trino.spi.block.IntArrayBlock;
import java.util.*;

import static io.trino.spi.type.IntegerType.INTEGER;

/** Force ordinary growth past the cutoff, then verify every ID again in a different order. */
public final class LargeChecks {
    static final int GROUPS = 3_200_000;
    static final int PAGE = 4099;

    public static void main(String[] args) {
        long rows = 0;
        for (boolean addFirst : List.of(false,true)) {
            GroupByHash table = new FlatGroupByHash(List.of(INTEGER),addFirst,1,false,ProbeChecks.COMPILER,()->true);
            boolean seenBoundary = false;
            for (int pass=0;pass<2;pass++) {
                for (int j=0;j<GROUPS;j+=PAGE) {
                    int n = Math.min(PAGE,GROUPS-j);
                    int[] keys = new int[2*n];
                    int[] expected = new int[2*n];
                    for (int i=0;i<n;i++) {
                        int id = pass==0 ? j+i : GROUPS-1-j-i;
                        keys[2*i] = keys[2*i+1] = id*15485863;
                        expected[2*i] = expected[2*i+1] = id;
                    }
                    Page page = new Page(new IntArrayBlock(keys.length,Optional.empty(),keys));
                    if (addFirst && !table.addPage(page).process()) {
                        throw new AssertionError("unexpected addPage yield");
                    }
                    Work<int[]> work = table.getGroupIds(page);
                    if (!work.process() || !Arrays.equals(work.getResult(),expected)) {
                        throw new AssertionError("wrong IDs at position "+j);
                    }
                    rows+=keys.length;
                    if (table.getCapacity()==(1<<21)) seenBoundary = true;
                }
                if (!seenBoundary || table.getCapacity()!=(1<<22) || table.getGroupCount()!=GROUPS) {
                    throw new AssertionError("missing boundary or wrong group count");
                }
            }
        }
        System.out.printf("OK %,d row-ID comparisons, duplicates, both paths, growth through 2^21 to 2^22 slots%n",rows);
    }
}

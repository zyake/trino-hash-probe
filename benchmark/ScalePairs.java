package io.trino.operator;

/** Follow-up with the same load factor across powers of two. */
public final class ScalePairs {
    public static void main(String[] args) {
        int seed = Integer.parseInt(args[0]);
        for (int i = 0; i <= 6; i++) {
            int groups = 100000 << ((seed & 1) == 0 ? i : 6-i);
            ProbePairs.bench("random_" + groups, groups, false, seed);
        }
    }
}

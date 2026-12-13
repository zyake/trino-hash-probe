"""Make a separate test-only switchable version. Do not apply this file to Trino."""
from pathlib import Path

folder = Path("build/switch")
folder.mkdir(parents=True, exist_ok=True)
src = Path("patched/FlatGroupByHash.java").read_text()
field = '    private final FlatHash flatHash;'
new = '''
    // Benchmark only. The low bit chooses the treatment. Higher bits identify the query.
    private static final java.util.concurrent.atomic.AtomicInteger LAST = new java.util.concurrent.atomic.AtomicInteger(-1);
    private final boolean early = trial();

    private static boolean trial()
    {
        try {
            int token = Integer.parseInt(java.nio.file.Files.readString(java.nio.file.Path.of("/tmp/bench/mode")));
            if (LAST.getAndSet(token) != token) {
                System.err.println("PROBE_TRIAL_" + token);
            }
            return (token & 1) != 0;
        }
        catch (java.io.IOException e) {
            throw new java.io.UncheckedIOException(e);
        }
    }
'''
probe = '                flatHash.prefetchFirstBuckets(hashes, batchSize);'
assert src.count(field)==1 and src.count(probe)==2
src = src.replace(field,field+new).replace(probe,'''                if (early) {
    '''+probe+'''
                }''')
(folder/'FlatGroupByHash.java').write_text(src)

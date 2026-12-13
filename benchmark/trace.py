"""Create a diagnostic build that counts how many positions actually reach the prepass."""
from pathlib import Path
source=Path('guarded/FlatHash.java').read_text()
source=source.replace('    private int nextGroupId;', '''    private int nextGroupId;
    private long probeRows;
    private long earlyRows;''')
source=source.replace('        if (capacity < MIN_PREFETCH_CAPACITY) {','''        probeRows += batchSize;
        if (capacity < MIN_PREFETCH_CAPACITY) {''')
source=source.replace('        int mismatch = 0;', '''        earlyRows += batchSize;
        int mismatch = 0;''')
source=source.replace('        control = null;', '''        System.err.println("PROBE_TABLE_" + nextGroupId + "," + capacity + "," + probeRows + "," + earlyRows);
        control = null;''')
assert source.count('PROBE_TABLE_')==1 and source.count('earlyRows')==3
out=Path('build/trace')
out.mkdir(exist_ok=True,parents=True)
(out/'FlatHash.java').write_text(source)

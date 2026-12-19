from pathlib import Path
def source(name):return Path('original/'+name+'.java').read_text()
def save(mode,s,t=None):
 d=Path('build')/mode
 d.mkdir(exist_ok=True,parents=True)
 (d/'FlatHash.java').write_text(s)
 (d/'FlatGroupByHash.java').write_text(t or source('FlatGroupByHash'))
def add(s,needle,code):
 assert s.count(needle)==1,needle
 return s.replace(needle,needle+code)
token='''
    private static final java.util.concurrent.atomic.AtomicInteger lastTrial = new java.util.concurrent.atomic.AtomicInteger(-1);
    private static int token() {
        try {
            int t=Integer.parseInt(java.nio.file.Files.readString(java.nio.file.Path.of("/tmp/bench/mode")));
            if (lastTrial.getAndSet(t)!=t) System.err.println("TRIAL_" + t);
            return t;
        } catch (java.io.IOException e) {throw new java.io.UncheckedIOException(e);}
    }
    private final int trial=token();
'''
def trace():
 s=add(source('FlatHash'),'    private int nextGroupId;',token+'''
    private long requests, checks, moves, resizeProbes, resizes, maxDepth, hitVectors, insertVectors, firstHits, firstInserts, homeHits, homeInserts, repeated, highLoad, highExtra;
    private int initial;
    private long[] histogram=new long[129];
    private int track(int index, int step, long hash) {
        int n = 1 + ((step-1)/8);
        histogram[Math.min(n,128)]++;
        maxDepth=Math.max(n,maxDepth);
        int home=bucket((int)(hash>>7));
        if (index>=0) {
            hitVectors+=n;
            if(n==1) firstHits++;
            if(index==home) homeHits++;
        } else {
            insertVectors+=n;
            if(n==1) firstInserts++;
            if(-index-1==home) homeInserts++;
        }
        if (nextGroupId*5L>=4L*capacity) {highLoad++; highExtra+=n-1;}
        return index;
    }
''')
 s=add(s,'        this.capacity = max(VECTOR_LENGTH, computeCapacity(expectedSize, DEFAULT_LOAD_FACTOR));','\n        initial = capacity;')
 s=add(s,'    private int getIndex(Block[] blocks, int position, long hash)\n    {','\n        requests++;')
 s=s.replace('return matchIndex;', 'return track(matchIndex,step,hash);').replace('return -emptyIndex - 1;', 'return track(-emptyIndex-1,step,hash);')
 s=add(s,'            if (valueIdentical(groupId, blocks, position, hash)) {','')
 s=s.replace('            if (valueIdentical(groupId, blocks, position, hash)) {','            checks++;\n            if (valueIdentical(groupId, blocks, position, hash)) {')
 s=add(s,'    private void rehash(int minimumRequiredCapacity)\n    {','\n        resizes++; moves+=nextGroupId;')
 s=add(s,'                // values are already distinct, so just find the first empty slot','\n                resizeProbes++;')
 s=add(s,'        checkState(!isReleasingOutput(), "already releasing output");\n        control = null;', '''
        System.err.println("MEASURE_" + trial+","+initial+","+capacity+","+nextGroupId+","+fixedRecordSize+","+cacheHashValue+","+requests+","+hitVectors+","+insertVectors+","+checks+","+firstHits+","+firstInserts+","+homeHits+","+homeInserts+","+resizes+","+moves+","+resizeProbes+","+maxDepth+","+highLoad+","+highExtra+","+Arrays.toString(histogram).replace(" ","").replace("[","").replace("]",""));''')
 save('trace',s)
if __name__=='__main__':trace()

def timed():
 # Experimental only. Standalone server processes controlled synthetic queries.
 s=add(source('FlatHash'),'    private int nextGroupId;',token+'''
    final int mode=trial%10;
    private static final VarHandle INT = MethodHandles.byteArrayViewVarHandle(int[].class, LITTLE_ENDIAN);
    private long[] packed;

    private int rawKey(int id) {
        return (int)INT.get(getFixedSizeRecords(id),getFixedRecordOffset(id)+1);
    }
    private long pair(int id) {
        return ((long)rawKey(id)<<32) | (id & 0xffffffffL);
    }
    private int direct(Block[] b, int pos, int key) {
        if (key<0 || key>=100000) throw new AssertionError("Outside known dense domain");
        int id=groupIdsByHash[key];
        return id>=0 ? id : addNewGroup(key,b,pos,0L);
    }
''')
 s=add(s,'        this.capacity = max(VECTOR_LENGTH, computeCapacity(expectedSize, DEFAULT_LOAD_FACTOR));','''
        if (mode==1 || mode==5) capacity=131072;
        if (mode==2) capacity=262144;
        if (mode==4) packed=new long[capacity];
        if (mode>=3 && (fixedRecordSize!=5 || cacheHashValue || hasVariableData)) throw new AssertionError("Only uncached INTEGER allowed");''')
 s=add(s,'        this.flatHashStrategy = other.flatHashStrategy;','\n        if(mode!=0) throw new AssertionError("Copy unsupported in experiment");')
 s=add(s,'                sizeOf(groupIdsByHash),','\n                packed == null ? 0 : sizeOf(packed),')
 s=add(s,'        control = null;','\n        packed = null;')
 s=add(s,'        // Construct the new hash table','\n        if(mode==4) packed=new long[capacity];')
 s=add(s,'                    groupIdsByHash[emptyIndex] = groupId;','\n                    if (mode==4) packed[emptyIndex]=pair(groupId);')
 s=add(s,'        flatHashStrategy.writeFlat(\n                blocks,\n                position,\n                fixedSizeRecords,\n                fixedRecordOffset + fixedValueOffset,\n                variableWidthChunk,\n                variableWidthChunkOffset);','''
        if (mode==4) packed[index]=pair(groupId);''')
 # Reuse the exact vector probing loop. Return a group id directly for hits in both specialized variants.
 for variant,comparison in [('Raw','''int id=groupIdsByHash[index];
                if (rawKey(id)==key) return id;'''),('Packed','''long pair=packed[index];
                if ((int)(pair>>32)==key) return (int)pair;''')]:
  start=s.index('    private int getIndex(')
  orig=s[start:s.index('    private int matchInVector(',start)]
  block=orig.replace('private int getIndex(Block[] blocks, int position, long hash)',f'private int insert{variant}(Block[] blocks, int position, long hash, int key)')
  a=block.index('            int matchIndex')
  b=block.index('            int emptyIndex')
  block=block[:a]+'''            long bits=match(controlVector,repeated);
            while(bits!=0) {
                int index=bucket(bucket+(Long.numberOfTrailingZeros(bits) >>> 3));
                '''+comparison+'''
                bits &= bits-1;
            }
'''+block[b:]
  block=block.replace('return -emptyIndex - 1;','return addNewGroup(emptyIndex,blocks,position,hash);')
  s=s[:start]+block+s[start:]
 s=add(s,'    private int nextGroupId;', '''
    void processSpecial(Block[] blocks,int start,int count,long[] hashes,int[] out) {
        if(blocks.length!=1 || !(blocks[0] instanceof io.trino.spi.block.IntArrayBlock in) || in.hasNull()) throw new AssertionError("Only plain no-null INTEGER");
        if(mode==3) {
            for(int i=0;i<count;i++) out[start+i]=insertRaw(blocks,start+i,hashes[i],in.getInt(start+i));
        } else if(mode==4) {
            for(int i=0;i<count;i++) out[start+i]=insertPacked(blocks,start+i,hashes[i],in.getInt(start+i));
        } else if(mode==5) {
            for(int i=0;i<count;i++) out[start+i]=direct(blocks,start+i,in.getInt(start+i));
        } else throw new AssertionError();
    }
''')
 t=source('FlatGroupByHash')
 start=t.index('                hashGenerator.hashBlocksBatched',t.index('class GetNonDictionaryGroupIdsWork'))
 end=t.index('                lastPosition +=',start)
 t=t[:start]+'''                if (flatHash.mode != 5) hashGenerator.hashBlocksBatched(blocks, hashes, lastPosition, batchSize);
                if (flatHash.mode>=3) {
                    flatHash.processSpecial(blocks,lastPosition,batchSize,hashes,groupIds);
                } else {
                    for (int i = 0, position = lastPosition; i < batchSize; i++, position++) {
                        groupIds[position] = flatHash.putIfAbsent(blocks, position, hashes[i]);
                    }
                }
'''+t[end:]
 save('timed',s,t)
if __name__=='__main__':timed()

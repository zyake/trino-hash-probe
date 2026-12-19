package io.trino.operator;

import io.trino.spi.Page;
import io.trino.spi.block.IntArrayBlock;
import io.trino.spi.type.TypeOperators;
import static io.trino.spi.type.IntegerType.INTEGER;
import java.lang.reflect.Field;
import java.util.*;

// The benchmark uses stock Trino 484 methods. Reflection only during preparation.
public final class Locality {
    static final TypeOperators types = new TypeOperators();
    static final FlatHashStrategyCompiler compiler = new FlatHashStrategyCompiler(types,new NullSafeHashCompiler(types));
    static volatile int[] sink;
    static <T> T read(Object o,String name,Class<T> cls) throws Exception {
        Field f=o.getClass().getDeclaredField(name);
        f.setAccessible(true);
        return cls.cast(f.get(o));
    }
    static Page[] pages(int[] keys) {
        Page[] list=new Page[(keys.length+8191)/8192];
        for(int i=0;i<list.length;i++){
            int[] v=Arrays.copyOfRange(keys,i*8192,Math.min(keys.length,(i+1)*8192));
            list[i]=new Page(new IntArrayBlock(v.length,Optional.empty(),v));
        }
        return list;
    }
    static int[] ids(FlatGroupByHash g,Page p){
        Work<int[]> w=g.getGroupIds(p);
        if(!w.process()) throw new AssertionError();
        return w.getResult();
    }
    static void checked(FlatGroupByHash g,Page[] list,int[] keys,int[] keyToId){
        int index=0;
        for(Page p:list)for(int id:ids(g,p))if(id!=keyToId[keys[index++]])throw new AssertionError("Bad id");
        if(index!=keys.length || g.getGroupCount()!=keyToId.length) throw new AssertionError("Insert");
    }
    static long time(FlatGroupByHash g,Page[] list,int reps){
        long s=System.nanoTime();
        for(int i=0;i<reps;i++)for(Page p:list)sink=ids(g,p);
        return System.nanoTime()-s;
    }
    record Trial(int table,String order,Page[] input,int reps){}
    static void bench(int n,int seed) throws Exception {
        int reps=800000/n;
        Random rand=new Random(42L+seed);
        int[] seq=new int[n];
        for(int i=0;i<n;i++)seq[i]=i;
        int[] rnd=seq.clone();
        for(int i=n-1;i>0;i--){int j=rand.nextInt(i+1);int t=rnd[i];rnd[i]=rnd[j];rnd[j]=t;}
        int[] inv=new int[n];
        for(int i=0;i<n;i++)inv[rnd[i]]=i;
        int[][] keyToId={seq,inv};
        FlatGroupByHash[] tabs=new FlatGroupByHash[2];
        int[] slots=null;
        byte[] control=null;
        for(int j=0;j<2;j++){
            tabs[j]=new FlatGroupByHash(List.of(INTEGER),false,n,false,compiler,()->true);
            checked(tabs[j],pages(seq),seq,seq);
            FlatHash h=read(tabs[j],"flatHash",FlatHash.class);
            int[] map=read(h,"groupIdsByHash",int[].class);
            byte[] bytes=read(h,"control",byte[].class);
            if(j==0){slots=map.clone();control=bytes.clone();}
            else {
                if(!Arrays.equals(slots,map)||!Arrays.equals(bytes,control))throw new AssertionError("Unequal slot map");
                // Reassign IDs only. Preserve the key at every slot and every probe path.
                byte[][] data=read(h,"fixedSizeRecords",byte[][].class);
                byte[][] old=Arrays.stream(data).map(a->a==null?null:a.clone()).toArray(byte[][]::new);
                for(int i=0;i<n;i++){
                    int v=inv[i];
                    System.arraycopy(old[i>>10],(i&1023)*5,data[v>>10],(v&1023)*5,5);
                }
                for(int i=0;i<map.length;i++)if(map[i]>=0)map[i]=inv[map[i]];
            }
        }
        int[] bucket=Arrays.stream(slots).filter(v->v>=0).toArray();
        if(bucket.length!=n)throw new AssertionError();
        List<Trial> tests=new ArrayList<>();
        for(String order:List.of("keys","shuffled","slots","runs8")){
            int[] v=switch(order){case "keys"->seq; case "shuffled"->rnd; case "slots"->bucket; default->new int[8*n];};
            if(order.equals("runs8"))for(int i=0;i<8*n;i++)v[i]=rnd[i/8];
            Page[] pages=pages(v);
            for(int j=0;j<2;j++){
                checked(tabs[j],pages,v,keyToId[j]);
                tests.add(new Trial(j,order,pages,order.equals("runs8")?1:reps));
            }
        }
        for(int round=-9;round<14;round++){
            Collections.shuffle(tests,rand);
            for(Trial t:tests){
                long ns=time(tabs[t.table],t.input,t.reps);
                int count=t.order.equals("runs8")?8*n:reps*n;
                if(round>=0)System.out.println(seed+","+n+","+tabs[t.table].getCapacity()+","+round+","+t.table+","+t.order+","+count+","+ns);
            }
        }
        for(int j=0;j<2;j++) checked(tabs[j],pages(rnd),rnd,keyToId[j]);
    }
    public static void main(String[] args) throws Exception{
        int seed=Integer.parseInt(args[0]);
        for(int n:(seed%2==0?new int[]{100000,800000}:new int[]{800000,100000}))bench(n,seed);
    }
}

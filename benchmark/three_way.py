"""Serial three-way comparison with independent processes and a common host clock."""
import contextlib
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import select
import subprocess as sp
import time
import uuid

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
OUT = ROOT / 'build/compare'
OUT.mkdir(exist_ok=True, parents=True)
VOLUME = os.environ['VOLUME']
DUCK, TRINO, CLIENT, MAIN = (os.environ[x] for x in ['DUCK','TRINO','CLIENT','MAIN'])
CASES = ('sum', '100k', '3.2M', '6.4M')
TABLES = {'dispersed':11796480, 'many':12800000, 'wide':12800000}
ORDER = [('original','guarded','duckdb'), ('duckdb','original','guarded'), ('guarded','duckdb','original')]
WARM, REPS = 6, 8
LIMIT = ['--cpus','4','--memory','3g','--network','none']
MARK = '.print END_OF_RESULT'
CPU_QUERY = "SELECT regexp_extract(content, 'usage_usec ([0-9]+)',1)::BIGINT FROM read_text('/sys/fs/cgroup/cpu.stat');"


def require(ok, what):
    if not ok:
        raise RuntimeError(str(what))


def docker(*args):
    return sp.check_output(['docker',*args], text=True, timeout=120).strip()


def cases():
    fixtures = json.loads(Path('queries.json').read_text())
    result = {'sum':[*fixtures['sum'],11796480], '100k':[*fixtures['group'],11796480]}
    for key, table, ref, groups in [('3.2M','many','large',3200000),('6.4M','wide','wide',6400000)]:
        with open(f'runs/{ref}-reference.csv') as f:
            totals,*rows=[list(map(int,r)) for r in csv.reader(f)]
        require(totals==[12800000,groups,64028744685] and len(rows)==10, totals)
        result[key]=[fixtures['group'][0].replace('dispersed',table),rows,12800000]
    return result


class Pipe:
    def __init__(self, *args):
        self.p = sp.Popen(['docker',*args], stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0)

    def request(self, text, end=b'\n'):
        self.p.stdin.write((text+'\n').encode())
        buf = bytearray()
        while not buf.endswith(end):
            if not select.select([self.p.stdout],[],[],125)[0]:
                raise TimeoutError(text)
            part = os.read(self.p.stdout.fileno(),65536)
            if not part:
                raise RuntimeError((text,bytes(buf)[:300],self.p.poll()))
            buf += part
        return buf[:-len(end)].decode().strip()

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=10)
        except sp.TimeoutExpired:
            self.p.terminate()
            self.p.wait(timeout=10)
        self.p.stdout.close()


@contextlib.contextmanager
def engine(mode, tag):
    with contextlib.ExitStack() as stack:
        if mode == 'duckdb':
            name='probe-duck-'+uuid.uuid4().hex[:12]
            cli=Pipe('run','--rm','--name',name,'-i',*LIMIT,'-v',VOLUME+':/bench:ro',
                     DUCK,'/duckdb','-csv','-noheader','-bail')
            stack.callback(cli.close)
            def submit(sql):
                return cli.request(sql+'\n'+MARK, b'END_OF_RESULT\n')
            def execute(sql):
                return {'rows':[list(map(int,r)) for r in csv.reader(submit(sql+';').splitlines())]}
            def cpu():
                return int(submit(CPU_QUERY))
            version=submit("SET threads=4; SET memory_limit='2GB'; SELECT version(),current_setting('threads'),current_setting('memory_limit');")
            require(version.startswith('v2.0.1,4,'),version)
            for table,n in TABLES.items():
                submit(f"CREATE VIEW {table} AS FROM read_parquet('/bench/{table}/*.parquet');")
                require(submit(f'SELECT count(*) FROM {table};')==str(n),table)
            info={'version':version}
        else:
            cid=docker('run','-d','--rm',*LIMIT,'-v',VOLUME+':/tmp/bench:ro',
                       '-v',f'{ROOT}/lake.properties:/etc/trino/catalog/lake.properties:ro',
                       '-v',f'{ROOT}/build/{mode}.jar:{MAIN}:ro',TRINO)
            stack.callback(docker,'stop','-t','5',cid)
            for _ in range(100):
                ready=sp.run(['docker','exec',cid,'curl','-fsS','http://127.0.0.1:8080/v1/info'],
                             capture_output=True,timeout=10)
                if ready.returncode==0 and not json.loads(ready.stdout)['starting']:
                    break
                time.sleep(0.5)
            else:
                raise TimeoutError('Trino did not become ready')
            api=docker('exec',cid,'javap','-p','-classpath',MAIN,'io.trino.operator.FlatHash')
            require(('MIN_PREFETCH_CAPACITY' in api)==(mode=='guarded'),mode)
            require(('prefetchFirstBuckets' in api)==(mode=='guarded'),mode)
            cli=Pipe('run','--rm','-i','--network','container:'+cid,'--memory','256m','--cpus','1',
                     '-v',f'{ROOT}:/lab:ro','-w','/lab',CLIENT,'python','-Bu','three_client.py')
            stack.callback(cli.close)
            poll=Pipe('exec','-i',cid,'bash','-c',
                      'while read -r cmd; do read -r key val < /sys/fs/cgroup/cpu.stat; echo "$val"; done')
            stack.callback(poll.close)
            def cpu():
                return int(poll.request('sample'))
            def execute(sql):
                return json.loads(cli.request(sql))
            version=execute('SELECT version()')['rows'][0][0]
            concurrency=execute("SHOW SESSION LIKE 'task_concurrency'")['rows'][0][1]
            require(version=='484' and concurrency=='4',(version,concurrency))
            execute('CREATE SCHEMA IF NOT EXISTS lake.bench')
            for table,n in TABLES.items():
                execute(f"CREATE TABLE {table} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{table}/')")
                require(execute('ANALYZE '+table)['rows']==[[n]],table)
            info={'version':version,'task_concurrency':concurrency,'guarded':mode=='guarded'}
        # Measure sampler floor separately. Leave the observed totals unadjusted.
        readings=[cpu() for _ in range(11)]
        info['sample_gaps_us']=[b-a for a,b in zip(readings,readings[1:])]
        info['cases']=CASES
        (OUT/f'{tag}.json').write_text(json.dumps(info,indent=2)+'\n')
        yield execute,cpu


def main():
    work=cases()
    (OUT/'queries.json').write_text(json.dumps(work,indent=2)+'\n')
    for fork,order in enumerate(ORDER,1):
        for slot,mode in enumerate(order,1):
            tag=f'{fork}-{mode}'
            if (OUT/f'{tag}.jsonl').exists():
                raise FileExistsError(tag)
            print('Starting',tag,flush=True)
            rng=random.Random(100900+fork)
            with engine(mode,tag) as (execute,cpu), (OUT/f'{tag}.tmp').open('w') as out:
                for r in range(-WARM,REPS):
                    for case in rng.sample(CASES,len(CASES)):
                        sql,expected,n=work[case]
                        before=cpu()
                        start=time.perf_counter_ns()
                        answer=execute(sql)
                        ms=round((time.perf_counter_ns()-start)/1e6,6)
                        cpu_ms=(cpu()-before)/1000
                        result=answer.pop('rows')
                        require(result==expected,(tag,case,result))
                        require(cpu_ms>0,(tag,case,cpu_ms))
                        if mode!='duckdb':
                            require(answer['input_rows']==n and answer['spilled']==0,answer)
                        digest=hashlib.sha256(json.dumps(result,separators=(',',':')).encode()).hexdigest()
                        rec=dict(fork=fork,slot=slot,mode=mode,case=case,round=r,ms=ms,cpu_ms=cpu_ms,sha256=digest,**answer)
                        print(json.dumps(rec,separators=(',',':')),file=out,flush=True)
                    if r in (-1,REPS-1):
                        print(tag,'round',r,'complete',flush=True)
            (OUT/f'{tag}.tmp').replace(OUT/f'{tag}.jsonl')


if __name__=='__main__':
    main()

"""Serial four-way comparison with independent processes and a common host clock."""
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
OUT = ROOT / 'runs'
OUT.mkdir(exist_ok=True, parents=True)
VOLUME = os.environ['VOLUME']
DUCK, TRINO, CLIENT, MAIN = (os.environ[x] for x in ['DUCK','TRINO','CLIENT','MAIN'])
CASES = ('sum', 'group', 'cast')
TABLES = {'dispersed':11796480}
ORDER = [('duckdb','stock','packed','dense'), ('packed','dense','duckdb','stock'), ('dense','stock','packed','duckdb')]
WARM, REPS = 16, 20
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
    result={k:[*fixtures[k],11796480] for k in ['sum','group']}
    result['cast']=[result['group'][0].replace('sum(cents)','sum(CAST(cents AS bigint))'),result['group'][1],11796480]
    assert result['cast'][0]!=result['group'][0]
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
                if sql.startswith('EXPLAIN'):
                    return {'plan':submit(sql+';')}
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
            opt=[]
            if mode!='stock':
                opt=['-v',f'{ROOT}/build/optimized.jar:{MAIN}:ro','-e','JAVA_TOOL_OPTIONS=-Dbench.lookup='+{'packed':'4','dense':'5'}[mode]]
            cid=docker('run','-d','--rm',*LIMIT,'-v',VOLUME+':/tmp/bench:ro',
                       '-v',f'{ROOT}/lake.properties:/etc/trino/catalog/lake.properties:ro',
                       *opt,TRINO)
            stack.callback(docker,'stop','-t','5',cid)
            for _ in range(100):
                ready=sp.run(['docker','exec',cid,'curl','-fsS','http://127.0.0.1:8080/v1/info'],
                             capture_output=True,timeout=10)
                if ready.returncode==0 and not json.loads(ready.stdout)['starting']:
                    break
                time.sleep(0.5)
            else:
                raise TimeoutError('Trino did not become ready')
            if mode!='stock':
                properties=docker('exec',cid,'jcmd','1','VM.system_properties')
                require('bench.lookup='+{'packed':'4','dense':'5'}[mode] in properties,mode)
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
            info={'version':version,'task_concurrency':concurrency,'mode':mode}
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
                print('Already complete',tag,flush=True)
                continue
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
                full="SELECT customer_id,sum(cents),count(*) FROM dispersed GROUP BY customer_id ORDER BY customer_id"
                rows=execute(full)['rows']
                digest=hashlib.sha256(''.join(f'{k},{s},{c}\n' for k,s,c in rows).encode()).hexdigest()
                require(len(rows)==100000 and digest==Path('runs/oracle.txt').read_text().split()[0],(mode,digest))
                plans={}
                for case in CASES:
                    statement='EXPLAIN ANALYZE '+work[case][0]
                    if mode=='duckdb':
                        plans[case]=execute(statement)['plan']
                    else:
                        plans[case]=execute(statement)['rows'][0][0]
                (OUT/f'{tag}.check').write_text(json.dumps(dict(groups=len(rows),digest=digest,plans=plans),indent=2))
            (OUT/f'{tag}.tmp').replace(OUT/f'{tag}.jsonl')


if __name__=='__main__':
    main()

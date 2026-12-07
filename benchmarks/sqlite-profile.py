"""Reproducible synthetic cold-build profile for the Rust go/no-go assessment."""
import cProfile,gzip,json,pstats,sys,tempfile,time,resource
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.vocab import build

def main():
    output=Path(sys.argv[1]);n=20000
    with tempfile.TemporaryDirectory() as tmp:
        source=Path(tmp)/'dictionary.gz';db=Path(tmp)/'master.sqlite'
        with gzip.open(source,'wt',encoding='utf-8') as f:
            f.write('<JMdict version="1.10" created="2026-12-07">')
            for i in range(n):
                f.write(f'<entry><ent_seq>{1000000+i}</ent_seq><k_ele><keb>語{i}</keb></k_ele><r_ele><reb>ご{i}</reb></r_ele><sense><pos>n</pos><gloss>word {i}</gloss><gloss xml:lang="zho">词{i}</gloss></sense></entry>')
            f.write('</JMdict>')
        profile=cProfile.Profile();start=time.perf_counter();profile.enable()
        counts=build(source,db,expected_entries=n);profile.disable()
        elapsed=time.perf_counter()-start;stats=pstats.Stats(profile)
        sqlite_self=sum(v[2] for k,v in stats.stats.items() if 'sqlite3' in k[2])
        rows=sorted(stats.stats.items(),key=lambda item:item[1][2],reverse=True)[:12]
        report=dict(scope='synthetic JMdict NG SQLite build, profiled; no Rust implementation timed',entries=n,counts=counts,
                    elapsed_seconds=round(elapsed,3),profiled_self_seconds=round(stats.total_tt,3),
                    sqlite_native_self_seconds=round(sqlite_self,3),
                    sqlite_native_share=round(sqlite_self/stats.total_tt,4),
                    peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
                    top=[dict(function=k[2],calls=v[1],self_seconds=round(v[2],4)) for k,v in rows],
                    recommendation='Defer Rust rewrite until an actual full-source profile and an equivalent Rust implementation demonstrate net benefit; SQLite native work is not removed by changing host language.')
        output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()

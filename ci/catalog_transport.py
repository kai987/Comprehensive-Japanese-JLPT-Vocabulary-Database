"""CI-only transport for a sealed public catalog. No changes to producer hash."""
import argparse, hashlib, json, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path,PurePosixPath
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import public_catalog as pc
from scripts.frozen_validation import load_lock,validate_lock

BUNDLE='catalog.tar.zst'
MAX_ARCHIVE_BYTES=pc.MAX_BYTES+2*1024*1024
# The full paged catalog has about 2,800 files/directories. Keep bounded
# headroom for dictionary growth; semantic validation still allowlists paths.
MAX_MEMBERS=4096

def pack(root,archive,producer,today=None,*,frozen=None):
    root,archive=Path(root),Path(archive)
    if frozen is not None:validate_lock(frozen,'catalog')
    pc.check(root,producer,today,frozen=frozen)
    if archive.exists() or archive.is_symlink():raise FileExistsError(archive)
    if root.resolve() in archive.resolve().parents:raise ValueError('archive inside source catalog')
    archive.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catalog-pack-',dir=archive.parent) as tmp:
        out=Path(tmp)/BUNDLE
        with subprocess.Popen(['tar','--format=ustar','-C',str(root),'-cf','-','.'],stdout=subprocess.PIPE) as tar:
            try:
                subprocess.run(['zstd','-q','-T2','-3','-o',str(out)],stdin=tar.stdout,check=True)
            finally:tar.stdout.close()
            if tar.wait()!=0:raise ValueError('tar packing failed')
        pc.require(out.stat().st_size<=MAX_ARCHIVE_BYTES,'compressed catalog exceeds size budget')
        info=pc.hash_file(out)
        if archive.exists() or archive.is_symlink():raise FileExistsError(archive)
        out.rename(archive)
    return info

def extract_stream(stream,root):
    seen=set();total=0;count=0
    with tarfile.open(fileobj=stream,mode='r|') as tar:
        for member in tar:
            count+=1;pc.require(count<=MAX_MEMBERS,'too many catalog archive members')
            raw=member.name
            rel=PurePosixPath(raw)
            pc.require(not rel.is_absolute() and '..' not in rel.parts and '\\' not in raw,'unsafe archive path')
            pc.require(member.isdir() or member.type in (tarfile.REGTYPE,tarfile.AREGTYPE),'unsafe archive member type')
            pc.require(not member.issparse(),'sparse archive member not allowed')
            pc.require(rel not in seen,'duplicate archive member');seen.add(rel)
            if not rel.parts:
                pc.require(member.isdir(),'invalid archive root')
                continue
            dest=root.joinpath(*rel.parts)
            if member.isdir():
                dest.mkdir(parents=True,exist_ok=True);continue
            pc.require(rel.suffix=='.json','non-JSON catalog member')
            total+=member.size;pc.require(0<=member.size and total<=MAX_ARCHIVE_BYTES,'archive exceeds size budget')
            dest.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as src,dest.open('xb') as dst:
                shutil.copyfileobj(src,dst,1024*1024)
            pc.require(dest.stat().st_size==member.size,'truncated archive member')
    # Consume bounded tar padding and force zstd to validate the complete frame.
    tail=stream.read(1024*1024+1)
    pc.require(len(tail)<=1024*1024 and not tail.strip(b'\0'),'unexpected archive trailing data')

def restore(download,output,producer,*,expected_sha=None,allow_legacy=False,today=None,frozen=None):
    download,output=Path(download),Path(output)
    if frozen is not None:validate_lock(frozen,'catalog')
    if output.exists() or output.is_symlink():raise FileExistsError(output)
    pc.require(download.is_dir() and not download.is_symlink(),'missing transport directory')
    pc.require(download.resolve()!=output.resolve() and download.resolve() not in output.resolve().parents,'invalid destination')
    entries=list(download.iterdir());archive=download/BUNDLE
    if not archive.exists() and not archive.is_symlink():
        pc.require(allow_legacy and expected_sha is None,'missing compressed catalog')
        summary=pc.check(download,producer,today,frozen=frozen)
        output.parent.mkdir(parents=True,exist_ok=True)
        download.rename(output);return summary
    pc.require(len(entries)==1 and archive.is_file() and not archive.is_symlink(),'unexpected transport files')
    pc.require(archive.stat().st_size<=MAX_ARCHIVE_BYTES,'compressed catalog exceeds size budget')
    if expected_sha is not None:
        pc.require(pc.hash_file(archive)['sha256']==expected_sha,'transport SHA-256 mismatch')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catalog-unpack-',dir=output.parent) as tmp:
        root=Path(tmp)/'catalog';root.mkdir()
        with subprocess.Popen(['zstd','-q','-d','-c','--',str(archive)],stdout=subprocess.PIPE) as proc:
            try:
                extract_stream(proc.stdout,root)
            except BaseException:
                proc.kill();proc.wait();raise
            finally:proc.stdout.close()
            pc.require(proc.wait()==0,'zstd decompression failed')
        summary=pc.check(root,producer,today,frozen=frozen)
        if output.exists() or output.is_symlink():raise FileExistsError(output)
        root.rename(output)
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('pack');q.add_argument('root');q.add_argument('archive');q.add_argument('producer')
    r=s.add_parser('restore');r.add_argument('download');r.add_argument('output');r.add_argument('producer')
    r.add_argument('--sha256');r.add_argument('--allow-legacy',action='store_true')
    for parser in (q,r):parser.add_argument('--frozen-lock',type=Path,help='pinned historical catalog validation context')
    a=p.parse_args()
    try:
        frozen=load_lock(a.frozen_lock,'catalog') if a.frozen_lock else None
        if a.cmd=='pack':result=pack(a.root,a.archive,a.producer,frozen=frozen)
        else:
            if not a.allow_legacy and not a.sha256:p.error('restore requires --sha256 unless --allow-legacy is explicit')
            result=restore(a.download,a.output,a.producer,expected_sha=a.sha256,allow_legacy=a.allow_legacy,frozen=frozen)
        print(json.dumps(result,ensure_ascii=False))
    except (ValueError,OSError,tarfile.TarError,subprocess.SubprocessError) as e:p.exit(1,f'Catalog transport failed: {e}\n')
if __name__=='__main__':main()

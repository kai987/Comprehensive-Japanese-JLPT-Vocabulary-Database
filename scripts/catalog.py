"""Stable catalog facade and CLI: local query and public export."""
import argparse
from http.server import ThreadingHTTPServer
try:
    from .frequencies import ro,norm,digest
    from .catalog_common import (LICENSE,CREDITS,meta,js,qrows,example_query,example_rows,checked_ids,batch_rows,example_rows_many,assemble_entry,base_entry,base_entries,EXPORT_BATCH_ENTRIES)
    from .public_tomoshi import open_tomoshi,import_translations,import_notes
    from .catalog_export import export,_export,write_public_indices,prepare_public_indices
    from .catalog_local import Catalog,handler
except ImportError:
    from frequencies import ro,norm,digest
    from catalog_common import (LICENSE,CREDITS,meta,js,qrows,example_query,example_rows,checked_ids,batch_rows,example_rows_many,assemble_entry,base_entry,base_entries,EXPORT_BATCH_ENTRIES)
    from public_tomoshi import open_tomoshi,import_translations,import_notes
    from catalog_export import export,_export,write_public_indices,prepare_public_indices
    from catalog_local import Catalog,handler

def main():
    p=argparse.ArgumentParser(description=__doc__); subs=p.add_subparsers(dest='command',required=True)
    e=subs.add_parser('export'); e.add_argument('master'); e.add_argument('output'); e.add_argument('--examples'); e.add_argument('--tomoshi')
    e.add_argument('--japanese-sources')
    s=subs.add_parser('serve'); s.add_argument('master'); s.add_argument('dist'); s.add_argument('--port',type=int,default=8765)
    s.add_argument('--japanese-catalog',help='sealed public catalog with the same master snapshot')
    for key in ('examples','chinese','frequency','exams','priority'): s.add_argument('--'+key)
    a=p.parse_args()
    if a.command=='export': print(js(export(a.master,a.output,a.examples,a.tomoshi,japanese_sources=a.japanese_sources)))
    else:
        c=Catalog(a.master,japanese_catalog=a.japanese_catalog,**{k:getattr(a,k) for k in ('examples','chinese','frequency','exams','priority')})
        with ThreadingHTTPServer(('127.0.0.1',a.port),handler(c,a.dist)) as server:
            print(f'http://127.0.0.1:{server.server_port}/',flush=True); server.serve_forever()
if __name__=='__main__': main()

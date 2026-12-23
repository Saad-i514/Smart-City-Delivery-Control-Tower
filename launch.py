"""Launch the built Three.js dashboard and Python API with one local command."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent

def environment():
    path=ROOT/'.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            key,separator,value=line.partition('=')
            if separator and key.strip() in ('OPENAI_API_KEY','OPENAI_MODEL'):
                value=value.strip().strip('\"\'')
                if value:os.environ[key.strip()]=value

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--build',action='store_true')
    args=parser.parse_args()
    environment()
    front=ROOT/'frontend'
    if args.build or not (front/'dist'/'index.html').exists():
        node=shutil.which('node')
        if not node or not (front/'node_modules'/'vite'/'bin'/'vite.js').exists():
            raise SystemExit('Install Node.js and run npm install in frontend first. See README.md.')
        subprocess.run([node,str(front/'node_modules'/'typescript'/'bin'/'tsc'),'--noEmit'],cwd=front,check=True)
        subprocess.run([node,str(front/'node_modules'/'vite'/'bin'/'vite.js'),'build'],cwd=front,check=True)
    os.chdir(ROOT)
    import uvicorn
    print(f'Control tower: http://127.0.0.1:{args.port}',flush=True)
    uvicorn.run('backend.tower.api:app',host='127.0.0.1',port=args.port,log_level='warning')

if __name__=='__main__':main()

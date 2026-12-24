"""Opt-in acceptance run, recording only IDs, aggregate metrics and errors."""
import os, json, sys, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    source=os.getenv('SOCIALAPI_ACCEPTANCE_CASES')
    if not source:
        raise SystemExit('Set SOCIALAPI_ACCEPTANCE_CASES to a JSON file containing results with id/url.')
    from fastapi.testclient import TestClient
    from app.main import create_app
    cases=json.loads(Path(source).read_text(encoding='utf-8'))['results']
    rows=[]
    with tempfile.TemporaryDirectory() as folder:
        with TestClient(create_app(data_dir=folder)) as client:
            for case in cases:
                started=time.monotonic()
                response=client.post('/v1/posts/metrics',headers={'X-API-Key':os.environ['API_KEY']},
                    json={'url':case['url'],'refresh':True,'max_age_seconds':0})
                payload=response.json()
                row={'id':case['id'],'ok':payload.get('ok'),'error':payload.get('error',{}).get('code'),
                    'ms':round((time.monotonic()-started)*1000),'metrics':payload.get('metrics'),
                    'identity':payload.get('meta',{}).get('identity')}
                rows.append(row)
                print(json.dumps(row),flush=True)
    target=Path(os.environ['SOCIALAPI_ACCEPTANCE_OUTPUT'])
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(rows,indent=2),encoding='utf-8')

if __name__=='__main__':main()

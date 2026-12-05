"""Upload a file through the same resumable chunked API the website uses. Usage: upload_cli.py BASE FILE [mode] [dub]"""
import json, os, sys, urllib.request
base, path = sys.argv[1], sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else 'general'; dub = len(sys.argv) > 4 and sys.argv[4] == '1'
def call(method, url, data=None, raw=None):
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    req = urllib.request.Request(base + url, data=body, method=method, headers={} if raw is not None else {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req))
size = os.path.getsize(path)
up = call('POST', '/api/uploads', dict(name=os.path.basename(path), size=size))
with open(path, 'rb') as f:
    off = 0
    while off < size:
        off = call('PUT', f"/api/uploads/{up['id']}?offset={off}", raw=f.read(8 << 20))['received']
p = call('POST', f"/api/uploads/{up['id']}/finish", dict(mode=mode, dub=dub, name=os.path.splitext(os.path.basename(path))[0]))
print(p['id'])

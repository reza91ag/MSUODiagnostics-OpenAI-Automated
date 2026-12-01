import json, random
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, HTTPServer
from functools import partial
base=Path(__file__).resolve().parent
root=json.loads((base/'assets/LiveJSON.json').read_text(encoding='utf-8'))
metadata=json.loads((base/'assets/Metadata.json').read_text(encoding='utf-8'))
def find(node,id):
    if node['id']==id: return node
    for child in node['children']:
        result=find(child,id)
        if result is not None: return result
def dup(id,type,value=None,children=None):
    return dict(id=id,type=type,value=value,children=children or [])
class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        try:
            if self.path!='/api': raise ValueError('Unknown endpoint')
            size=int(self.headers['Content-Length'])
            if size>65536: raise ValueError('Payload too large')
            request=json.loads(self.rfile.read(size))
            data=request['data']; id=data['id']; page=self.headers['page']
            if request['metadata']!=json.loads(metadata[id]): raise ValueError('Metadata mismatch')
            if id=='RefreshDashboard' and page=='Dashboard':
                result=find(root,page)
                find(result,'Temperature')['value']=round(random.uniform(20,29),1)
                find(result,'Humidity')['value']=random.randint(45,70)
            elif id=='AddDevice' and page=='Devices':
                result=find(root,page); name=find(data,'NewDeviceName')['value'].strip()
                if not name or len(name)>200: raise ValueError('Invalid device name')
                devices=find(result,'DeviceList')['children']; key=f'Device{len(devices)+1:03d}'
                devices.append(dup(key,'object',children=[dup(key+'_Name','string',name),dup(key+'_Online','boolean',True)]))
            elif id=='SettingsForm' and page=='Settings':
                result=find(root,id)
                for key in ['RefreshInterval','NotificationsEnabled']:
                    find(result,key)['value']=find(data,key)['value']
            else: raise ValueError('Unknown operation')
            body=json.dumps({'data':result}).encode(); self.send_response(200)
        except Exception as e:
            body=json.dumps({'error':str(e)}).encode(); self.send_response(400)
        self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(body)
if __name__=='__main__':
    HTTPServer(('127.0.0.1',3000),partial(Handler,directory=str(base/'www'))).serve_forever()

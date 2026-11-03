"""Use the installed McNeel MCP router over its standard stdio transport."""
import json, os, subprocess, threading, queue
from pathlib import Path

class RhinoBridge:
    def __enter__(self):
        path = Path(os.environ['APPDATA'])/'McNeel/Rhinoceros/ai/bin/rhino-mcp-router.exe'
        self.process = subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.messages = queue.Queue()
        def read():
            for line in self.process.stdout:
                try: self.messages.put(json.loads(line))
                except ValueError: pass
            self.messages.put({'error':{'message':'Rhino router exited'}})
        threading.Thread(target=read,daemon=True).start()
        self.counter = 0
        self.request('initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'TJ Local Draftsman','version':'0.2'}})
        self.send({'jsonrpc':'2.0','method':'notifications/initialized'})
        return self
    def send(self,message):
        self.process.stdin.write(json.dumps(message)+'\n')
        self.process.stdin.flush()
    def request(self,method,params):
        self.counter += 1
        ident = self.counter
        self.send({'jsonrpc':'2.0','id':ident,'method':method,'params':params})
        while True:
            message = self.messages.get(timeout=90)
            if message.get('id') == ident or ('error' in message and 'id' not in message):
                if 'error' in message: raise RuntimeError(str(message['error']))
                return message.get('result',{})
    def call(self,name,arguments):
        result = self.request('tools/call',{'name':name,'arguments':arguments})
        if result.get('isError'): raise RuntimeError(str(result))
        return result
    def __exit__(self,*args):
        self.process.terminate()
        self.process.wait(timeout=10)

if __name__ == '__main__':
    with RhinoBridge() as bridge:
        print(json.dumps(bridge.request('tools/list',{})))

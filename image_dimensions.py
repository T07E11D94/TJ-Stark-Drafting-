"""Read printed plan dimensions with a local vision model; convert units deterministically."""
import base64,io,json,re
from pathlib import Path
from PIL import Image
from attachments import resolve,ROOT

def mm(text):
    if not text:return None
    s=str(text).strip().replace('′',"'").replace('’',"'").replace('″','"').replace('”','"')
    m=re.fullmatch(r'''(\d+)\s*'\s*(\d+(?:\.\d+)?)?\s*"?''',s)
    if m:
        feet=float(m[1]);inches=float(m[2] or 0)
        return round(feet*304.8+inches*25.4,2) if inches<12 else None
    m=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(mm|cm|m)',s,re.I)
    if m:return round(float(m[1])*{'mm':1,'cm':10,'m':1000}[m[2].lower()],2)
    return None

def preview_bytes(path):
    with Image.open(path) as original:
        if original.width*original.height>160000000:raise ValueError('Image is too large to process safely.')
        original.draft('RGB',(4200,4200))
        im=original.convert('RGB');im.thumbnail((4200,4200))
        buf=io.BytesIO();im.save(buf,format='JPEG',quality=92)
        return buf.getvalue()

def read_dimensions(body):
    from app import request_json
    path=resolve(body.get('id'))
    cached=ROOT/(body['id']+'.dimensions.json')
    if cached.exists() and not body.get('refresh'):
        return json.loads(cached.read_text(encoding='utf-8'))
    if path.suffix not in ('.jpg','.jpeg','.png','.webp'):raise ValueError('Select an image.')
    model=body.get('model','gemma4:26b')
    info=request_json('http://127.0.0.1:11434/api/show',{'model':model})
    if 'vision' not in info.get('capabilities',[]):raise ValueError('Select your local Gemma vision model.')
    prompt='Read ONLY explicitly printed room dimensions in this architectural floor plan. Return JSON: {"rooms":[{"name":"room name exactly as printed","width_text":"first printed length, preserving feet and inches marks","depth_text":"second printed length","confidence":"high or uncertain","note":"any unreadable character or ambiguity"}]}. Include all visible dimensioned rooms. Never infer lengths from pixels, furniture or typical sizes. Use null when unreadable. Do not assume heights. Do not produce code.'
    data=request_json('http://127.0.0.1:11434/api/chat',{'model':model,'messages':[{'role':'user','content':prompt,'images':[base64.b64encode(preview_bytes(path)).decode()]}],'format':'json','stream':False,'options':{'temperature':0,'num_ctx':16384,'num_predict':2200}})
    result=json.loads(data['message']['content'])
    rooms=result.get('rooms',[])
    if not isinstance(rooms,list):raise ValueError('Vision model returned an invalid dimension table.')
    for room in rooms:
        room['width_mm']=mm(room.get('width_text'));room['depth_mm']=mm(room.get('depth_text'))
        room['requires_review']=room.get('confidence')!='high' or room['width_mm'] is None or room['depth_mm'] is None
    result={'image_id':body['id'],'rooms':rooms,'method':'Printed labels read by local vision; unit conversion calculated in Python. Review against the source image.','heights_available':False}
    (ROOT/(body['id']+'.dimensions.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

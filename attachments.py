"""Local-only CAD/image staging and explicit Rhino imports."""
import base64,json,re,uuid,math
from pathlib import Path
from rhino_bridge import RhinoBridge
from drafting import unpack
ROOT=Path(__file__).parent/'attachments'
ROOT.mkdir(exist_ok=True)
EXT={'.dwg','.dxf','.png','.jpg','.jpeg','.webp'}
def resolve(ident):
    if not re.fullmatch(r'[a-f0-9]{32}',str(ident)):raise ValueError('Invalid attachment ID')
    matches=list(ROOT.glob(str(ident)+'.*'))
    files=[p for p in matches if p.suffix in EXT and p.stem==str(ident)]
    if len(files)!=1:raise ValueError('Attachment not found')
    return files[0]
def upload(body):
    name=Path(str(body.get('name',''))).name
    ext=Path(name).suffix.lower()
    if ext not in EXT:raise ValueError('Choose DWG, DXF, PNG, JPEG or WebP.')
    data=base64.b64decode(body.get('data',''),validate=True)
    if not data or len(data)>40*1024*1024:raise ValueError('File must be between 1 byte and 40 MB.')
    if ext=='.png' and not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Invalid PNG file')
    if ext in ('.jpg','.jpeg') and not data.startswith(b'\xff\xd8'):raise ValueError('Invalid JPEG file')
    if ext=='.webp' and not (data[:4]==b'RIFF' and data[8:12]==b'WEBP'):raise ValueError('Invalid WebP file')
    if ext=='.dwg' and not data.startswith(b'AC10'):raise ValueError('Invalid DWG header')
    ident=uuid.uuid4().hex;path=ROOT/(ident+ext);path.write_bytes(data)
    (ROOT/(ident+'.json')).write_text(json.dumps({'name':name,'bytes':len(data)}),encoding='utf-8')
    return {'id':ident,'name':name,'kind':'cad' if ext in ('.dwg','.dxf') else 'image','url':'/attachment/'+ident}
def import_to_rhino(body):
    path=resolve(body.get('id'))
    with RhinoBridge() as bridge:
        slots=unpack(bridge.call('list_slots',{}))
        slot=body.get('slot') or (slots[0]['slotId'] if len(slots)==1 else None)
        if not slot:raise ValueError('Choose one live Rhino session.')
        if path.suffix in ('.dwg','.dxf'):
            script='''import json,Rhino
doc=__rhino_doc__
before=doc.Objects.Count
undo=doc.BeginUndoRecord('TJ CAD import')
try:
 options=Rhino.FileIO.FileDwgReadOptions()
 options.ImportUnreferencedLayers=False
 options.ImportUnreferencedBlocks=False
 ok=Rhino.FileIO.FileDwg.Read(PATH,doc,options)
 doc.Views.Redraw()
 print(json.dumps({'imported':ok,'objects_before':before,'objects_after':doc.Objects.Count,'units':str(doc.ModelUnitSystem),'note':'Review command history for unsupported CAD entities.'}))
finally:doc.EndUndoRecord(undo)
'''.replace('PATH',repr(str(path)))
        else:
            width=float(body.get('width',0));height=float(body.get('height',0))
            if not all(math.isfinite(n) and 0<n<=1e7 for n in (width,height)):raise ValueError('Supply explicit image-plane width and height in millimetres.')
            script='''import Rhino,json,System
doc=__rhino_doc__
if doc.ModelUnitSystem!=Rhino.UnitSystem.Millimeters:raise ValueError('Use a millimetre document for image placement.')
undo=doc.BeginUndoRecord('TJ image reference')
try:
 obj=doc.Objects.AddPictureFrame(Rhino.Geometry.Plane.WorldXY,PATH,False,WIDTH,HEIGHT,False,False)
 doc.Views.Redraw()
 print(json.dumps({'imported':obj!=System.Guid.Empty,'object_id':str(obj),'width_mm':WIDTH,'height_mm':HEIGHT,'note':'Reference picture only; not traced geometry.'}))
finally:doc.EndUndoRecord(undo)
'''.replace('PATH',repr(str(path))).replace('WIDTH',repr(width)).replace('HEIGHT',repr(height))
        result=unpack(bridge.call('run_python',{'slot':slot,'script':script}))
        if isinstance(result,dict) and result.get('error'):raise RuntimeError(result.get('message',str(result)))
        if not isinstance(result,dict) or not result.get('imported'):raise RuntimeError('Rhino could not confirm the import.')
        return result

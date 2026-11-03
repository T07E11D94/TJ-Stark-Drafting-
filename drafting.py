"""Restricted room-plan drafting. No model-generated executable code is accepted."""
import json, math, uuid
from pathlib import Path
from rhino_bridge import RhinoBridge

def validate(body):
    result = {}
    for key in ('width','depth','wall','door','window'):
        value = float(body[key])
        if not math.isfinite(value) or value <= 0 or value > 100000:
            raise ValueError('Dimensions must be positive millimetres, at most 100000.')
        result[key] = value
    if max(result['door'],result['window']) >= result['width']:
        raise ValueError('Openings must be smaller than the room width.')
    if result['wall'] >= min(result['width'],result['depth'])/2:
        raise ValueError('Wall thickness is too large.')
    return result

def unpack(result):
    for block in result.get('content',[]):
        if block.get('type') == 'text':
            try:
                payload=json.loads(block['text']).get('payload')
                if isinstance(payload,str):
                    for line in reversed(payload.splitlines()):
                        try:
                            parsed=json.loads(line)
                            if isinstance(parsed,dict):return parsed
                        except ValueError:pass
                return payload
            except (ValueError,AttributeError): pass
    raise RuntimeError('Rhino returned an unreadable response.')

def draft(body):
    dimensions = validate(body)
    slot = str(body.get('slot',''))
    if not slot: raise ValueError('Select a live Rhino session first.')
    job = 'TJ_Room_' + uuid.uuid4().hex[:10]
    target = str(Path(__file__).parent/'drawings'/f'{job}.3dm')
    Path(target).parent.mkdir(exist_ok=True)
    script = ROOM_SCRIPT.replace('__PARAMETERS__',repr(dimensions)).replace('__JOB__',repr(job)).replace('__TARGET__',repr(target))
    with RhinoBridge() as bridge:
        slots = unpack(bridge.call('list_slots',{}))
        if slot not in [s['slotId'] for s in slots]: raise ValueError('Selected Rhino session is no longer live.')
        bridge.call('get_context',{'slot':slot})
        result = unpack(bridge.call('run_python',{'slot':slot,'script':script}))
        if isinstance(result,dict) and result.get('error'):
            raise RuntimeError(result.get('message',str(result)))
    return {'rhino_result':result,'drawing':target,'dimensions_mm':dimensions,'job':job}

ROOM_SCRIPT = '''
import Rhino, System, json, math
from System.Drawing import Color
p = __PARAMETERS__
job = __JOB__
target = __TARGET__
doc = __rhino_doc__
if doc.ModelUnitSystem != Rhino.UnitSystem.Millimeters:
    raise ValueError('This first drafting tool requires a millimetre document. Units were not changed.')
W,D,T,A,B = [p[k] for k in ('width','depth','wall','door','window')]
layer = Rhino.DocObjects.Layer()
layer.Name = job
layer.Color = Color.FromArgb(40,130,180)
li = doc.Layers.Add(layer)
ids = []
undo = doc.BeginUndoRecord('TJ Local Draftsman room plan')
try:
    def add(geometry,name):
        attr = Rhino.DocObjects.ObjectAttributes()
        attr.LayerIndex = li
        attr.Name = job+'_'+name
        ident = doc.Objects.Add(geometry,attr)
        if ident == System.Guid.Empty: raise ValueError('Rhino failed to add '+name)
        ids.append(ident)
    def line(x1,y1,x2,y2,name):
        add(Rhino.Geometry.LineCurve(Rhino.Geometry.Point3d(x1,y1,0),Rhino.Geometry.Point3d(x2,y2,0)),name)
    l,r = (W-A)/2,(W+A)/2
    n,m = (W-B)/2,(W+B)/2
    # Two closed wall outlines. South door and north window gaps are real breaks.
    for points,name in [([(-T,-T),(n,-T),(n,0),(0,0),(0,D),(l,D),(l,D+T),(-T,D+T),(-T,-T)],'wall_left'), ([(m,-T),(W+T,-T),(W+T,D+T),(r,D+T),(r,D),(W,D),(W,0),(m,0),(m,-T)],'wall_right')]:
        add(Rhino.Geometry.PolylineCurve([Rhino.Geometry.Point3d(x,y,0) for x,y in points]),name)
    line(n,-T/3,m,-T/3,'window_glass_1')
    line(n,-2*T/3,m,-2*T/3,'window_glass_2')
    line(l,D,l,D-A,'door_leaf')
    plane = Rhino.Geometry.Plane(Rhino.Geometry.Point3d(l,D,0),Rhino.Geometry.Vector3d.XAxis,Rhino.Geometry.Vector3d.YAxis)
    add(Rhino.Geometry.ArcCurve(Rhino.Geometry.Arc(plane,A,math.pi/2)),'door_swing')
    # Swing arc extends below the hinge, into the room.
    arc_obj = doc.Objects.FindId(ids[-1])
    mirror = Rhino.Geometry.Transform.Mirror(Rhino.Geometry.Point3d(l,D,0),Rhino.Geometry.Vector3d.YAxis)
    doc.Objects.Transform(arc_obj.Id,mirror,True)
    # Transform may replace the ID; recover current scoped objects below.
    dimstyle = doc.DimStyles.Current
    for start,end,at,name in [(Rhino.Geometry.Point2d(0,0),Rhino.Geometry.Point2d(W,0),Rhino.Geometry.Point2d(W/2,-T-350),'width'),(Rhino.Geometry.Point2d(W,0),Rhino.Geometry.Point2d(W,D),Rhino.Geometry.Point2d(W+T+350,D/2),'depth')]:
        dimension_plane = Rhino.Geometry.Plane.WorldXY
        if name == 'depth':
            dimension_plane = Rhino.Geometry.Plane(Rhino.Geometry.Point3d(W,0,0),Rhino.Geometry.Vector3d.YAxis,-Rhino.Geometry.Vector3d.XAxis)
            start,end,at = Rhino.Geometry.Point2d(0,0),Rhino.Geometry.Point2d(D,0),Rhino.Geometry.Point2d(D/2,-T-350)
        dimension = Rhino.Geometry.LinearDimension(dimension_plane,start,end,at)
        dimension.DimensionStyleId = dimstyle.Id
        add(dimension,name)
    objects = [o for o in doc.Objects if o.Attributes.LayerIndex == li]
    valid = all(o.Geometry.IsValid for o in objects)
    closed_walls = [o.Geometry.IsClosed for o in objects if o.Attributes.Name.endswith(('wall_left','wall_right'))]
    if not valid or closed_walls != [True,True]: raise ValueError('Geometry validation failed')
    group = doc.Groups.Add(job)
    doc.Groups.AddToGroup(group,[o.Id for o in objects])
    output = Rhino.FileIO.File3dm()
    saved_layer = Rhino.DocObjects.Layer()
    saved_layer.Name = job
    output.Layers.Add(saved_layer)
    for obj in objects:
        attributes = obj.Attributes.Duplicate()
        attributes.LayerIndex = 0
        output.Objects.Add(obj.Geometry,attributes)
    if not output.Write(target,8): raise ValueError('Could not save drawing snapshot')
    doc.Views.Redraw()
    print(json.dumps({'created':len(objects),'valid':valid,'closed_wall_outlines':len(closed_walls),'internal_width_mm':W,'internal_depth_mm':D,'internal_area_m2':W*D/1000000,'saved':target,'layer':job}))
except:
    for obj in list(doc.Objects):
        if obj.Attributes.LayerIndex == li: doc.Objects.Delete(obj.Id,True)
    raise
finally:
    doc.EndUndoRecord(undo)
'''

def draft_3d(body):
    p=validate(body)
    for k in ('height','door_height','window_height','sill'):
        if body.get(k) is None:raise ValueError('3D requires an explicit '+k+' in millimetres.')
        p[k]=float(body[k])
        if not math.isfinite(p[k]) or p[k]<0 or p[k]>100000:raise ValueError('Invalid '+k)
    p['slab']=float(body.get('slab',0))
    if p['height']<=0 or p['door_height']<=0 or p['window_height']<=0:raise ValueError('Heights must be positive.')
    if p['door_height']>=p['height'] or p['sill']+p['window_height']>=p['height']:raise ValueError('Openings must fit below the top of the wall.')
    if not math.isfinite(p['slab']) or p['slab']<0 or p['slab']>2000:raise ValueError('Invalid slab thickness.')
    slot=str(body.get('slot',''))
    if not slot:raise ValueError('Choose a live Rhino session.')
    job='TJ_3D_Room_'+uuid.uuid4().hex[:10]
    target=str(Path(__file__).parent/'drawings'/f'{job}.3dm')
    Path(target).parent.mkdir(exist_ok=True)
    script=SOLID_SCRIPT.replace('__PARAMETERS__',repr(p)).replace('__JOB__',repr(job)).replace('__TARGET__',repr(target))
    with RhinoBridge() as bridge:
        slots=unpack(bridge.call('list_slots',{}))
        if slot not in [s['slotId'] for s in slots]:raise ValueError('Rhino session is not live.')
        bridge.call('get_context',{'slot':slot})
        result=unpack(bridge.call('run_python',{'slot':slot,'script':script}))
        if isinstance(result,dict) and result.get('error'):raise RuntimeError(result.get('message',str(result)))
        if not isinstance(result,dict) or not result.get('valid'):raise RuntimeError('Rhino did not return a valid drawing result.')
    return {'rhino_result':result,'drawing':target,'dimensions_mm':p,'job':job}

SOLID_SCRIPT='''
import Rhino,System,json
from System.Drawing import Color
doc=__rhino_doc__
if doc.ModelUnitSystem!=Rhino.UnitSystem.Millimeters:raise ValueError('Use a millimetre Rhino document.')
p=__PARAMETERS__;job=__JOB__;target=__TARGET__
W,D,T,H=p['width'],p['depth'],p['wall'],p['height']
def box(x0,y0,z0,x1,y1,z1):return Rhino.Geometry.Brep.CreateFromBox(Rhino.Geometry.BoundingBox(Rhino.Geometry.Point3d(x0,y0,z0),Rhino.Geometry.Point3d(x1,y1,z1)))
left=box(-T,-T,0,0,D+T,H);right=box(W,-T,0,W+T,D+T,H)
south=box(0,-T,0,W,0,H);north=box(0,D,0,W,D+T,H)
A,B=p['door'],p['window']
door=box((W-A)/2,-T-1,-1,(W+A)/2,1,p['door_height'])
window=box((W-B)/2,D-1,p['sill'],(W+B)/2,D+T+1,p['sill']+p['window_height'])
south_parts=Rhino.Geometry.Brep.CreateBooleanDifference(south,door,doc.ModelAbsoluteTolerance)
north_parts=Rhino.Geometry.Brep.CreateBooleanDifference(north,window,doc.ModelAbsoluteTolerance)
if not south_parts or not north_parts:raise ValueError('Opening booleans failed.')
parts=[('Wall_Left',left),('Wall_Right',right)]+[('Wall_Door',b) for b in south_parts]+[('Wall_Window',b) for b in north_parts]
if p['slab']>0:parts.append(('Slab',box(-T,-T,-p['slab'],W+T,D+T,0)))
if not all(b.IsValid and b.IsSolid for name,b in parts):raise ValueError('Non-solid or invalid geometry.')
expected=((W+2*T)*(D+2*T)-W*D)*H-A*T*p['door_height']-B*T*p['window_height']
actual=sum(Rhino.Geometry.VolumeMassProperties.Compute(b).Volume for name,b in parts if name!='Slab')
if abs(actual-expected)>max(1,expected*1e-7):raise ValueError('Wall volume does not match the opening dimensions.')
layer=Rhino.DocObjects.Layer();layer.Name=job;layer.Color=Color.FromArgb(190,195,205);li=doc.Layers.Add(layer)
undo=doc.BeginUndoRecord('TJ local 3D room');ids=[]
try:
 output=Rhino.FileIO.File3dm();saved_layer=Rhino.DocObjects.Layer();saved_layer.Name=job;saved_layer.Color=layer.Color;output.Layers.Add(saved_layer)
 for name,b in parts:
  a=Rhino.DocObjects.ObjectAttributes();a.LayerIndex=li;a.Name=job+'_'+name
  a.SetUserString('ElementClass','Slab' if name=='Slab' else 'Wall')
  a.SetUserString('Generator','TJ Local Draftsman')
  a.SetUserString('InputDimensions_mm',json.dumps(p))
  a.SetUserString('Verification','Valid solid; opening volumes checked. Regulatory compliance not checked.')
  ident=doc.Objects.AddBrep(b,a)
  if ident==System.Guid.Empty:raise ValueError('Failed to add solid')
  ids.append(ident);saved=a.Duplicate();saved.LayerIndex=0;output.Objects.AddBrep(b,saved)
 group=doc.Groups.Add(job);doc.Groups.AddToGroup(group,ids)
 if not output.Write(target,8):raise ValueError('Drawing could not be saved')
 for view in doc.Views:
  if view.ActiveViewport.Name=='Perspective':
   bounds=Rhino.Geometry.BoundingBox.Empty
   for name,b in parts:bounds.Union(b.GetBoundingBox(True))
   view.ActiveViewport.ZoomBoundingBox(bounds)
 doc.Views.Redraw()
 print(json.dumps({'created':len(ids),'valid':True,'all_closed_solids':True,'wall_volume_m3':actual/1e9,'opening_volume_check':True,'saved':target,'layer':job}))
except:
 for ident in ids:doc.Objects.Delete(ident,True)
 raise
finally:doc.EndUndoRecord(undo)
'''

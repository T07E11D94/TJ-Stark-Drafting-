"""Vectorize rendered plan wall fills locally. Produces a reviewable approximation."""
import json,io,subprocess,csv,statistics,math,uuid
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from attachments import resolve,ROOT
from image_dimensions import read_dimensions
from drafting import RhinoBridge,unpack

def analyze(body):
    ident=body['id'];path=resolve(ident)
    dimensions=read_dimensions({'id':ident,'model':'gemma4:26b'})
    with Image.open(path) as original:
        original.draft('RGB',(3600,3600));im=original.convert('RGB');im.thumbnail((3600,3600))
    rgb=np.asarray(im);height,width=rgb.shape[:2]
    # Target solid grey wall fills in coloured presentation plans. No furniture inference.
    dark=rgb.min(axis=2);light=rgb.max(axis=2)
    raw=((dark>=60)&(light<=125)&((light-dark)<=12)).astype('uint8')*255
    horizontal=cv2.morphologyEx(raw,cv2.MORPH_OPEN,np.ones((2,18),np.uint8))
    vertical=cv2.morphologyEx(raw,cv2.MORPH_OPEN,np.ones((18,2),np.uint8))
    mask=cv2.bitwise_or(horizontal,vertical)
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    cleaned=np.where(gray<65,0,255).astype('uint8')
    ok,data=cv2.imencode('.png',cleaned)
    if not ok:raise ValueError('Could not prepare OCR input')
    exe=Path(r'C:\Program Files\Tesseract-OCR\tesseract.exe')
    if not exe.exists():raise ValueError('Local Tesseract OCR is required for scale calibration.')
    ocr=subprocess.run([str(exe),'stdin','stdout','--psm','11','tsv'],input=data.tobytes(),capture_output=True,timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if ocr.returncode:raise ValueError('Local OCR failed')
    words=list(csv.DictReader(io.StringIO(ocr.stdout.decode('utf-8',errors='replace')),delimiter='\t'))
    labels={}
    for w in words:
        label=w.get('text','').upper().replace(' ','').strip()
        if label in ('KITCHEN','M.BEDROOM','LIVING','DINING','TOI.','P.TOI.','W.I.W'):
            labels.setdefault(label,[]).append((float(w['left'])+float(w['width'])/2,float(w['top'])+float(w['height'])/2))
    def bands(values):
        indices=np.flatnonzero(values);groups=[]
        for v in indices:
            if not groups or v>groups[-1][-1]+1:groups.append([int(v)])
            else:groups[-1].append(int(v))
        return [(g[0],g[-1]) for g in groups if len(g)>=4]
    estimates=[];evidence=[];used={};diagnostics=[]
    for room in dimensions['rooms']:
        name=room['name'].upper().replace(' ','').strip();positions=labels.get(name,[])
        occurrence=used.get(name,0);used[name]=occurrence+1
        if occurrence>=len(positions):continue
        x,y=positions[occurrence];x=int(x);y=int(y)
        cols=bands(np.mean(mask[max(0,y-3):min(height,y+4),:],axis=0)>150)
        rows=bands(np.mean(mask[:,max(0,x-3):min(width,x+4)],axis=1)>150)
        left=[b for b in cols if b[1]<x];right=[b for b in cols if b[0]>x]
        top=[b for b in rows if b[1]<y];bottom=[b for b in rows if b[0]>y]
        # Bedroom labels give an unambiguous horizontal clear width here.
        # The vertical scan can pass through a window, so do not require it.
        if 'BEDROOM' in name and left and right and room.get('width_mm'):
            dx=right[0][0]-left[-1][1]
            if dx>100:
                sx=room['width_mm']/dx
                estimates.append(sx)
                evidence.append({'room':name,'printed_width_mm':room['width_mm'],'detected_clear_width_pixels':dx,'scale_mm_per_pixel':sx,'axis':'horizontal; vertical ray crosses a window'})
                continue
        if not(left and right and top and bottom):
            diagnostics.append({'name':name,'point':[x,y],'found':[len(left),len(right),len(top),len(bottom)]});continue
        dx=right[0][0]-left[-1][1];dy=bottom[0][0]-top[-1][1]
        a,b=room.get('width_mm'),room.get('depth_mm')
        if not a or not b or min(dx,dy)<50:continue
        candidates=[(a/dx,b/dy),(a/dy,b/dx)]
        sx,sy=min(candidates,key=lambda s:abs(math.log(s[0]/s[1])))
        diagnostics.append({'name':name,'point':[x,y],'pixels':[dx,dy],'scale':[sx,sy]})
        if abs(sx-sy)/max(sx,sy)>.12:continue
        estimates.extend((sx,sy));evidence.append({'room':name,'printed_mm':[a,b],'detected_clear_pixels':[dx,dy],'scale_mm_per_pixel':[sx,sy]})
    if not estimates:
        (ROOT/(ident+'.calibration.json')).write_text(json.dumps({'labels':labels,'diagnostics':diagnostics},indent=2))
        raise ValueError('Could not establish scale from the printed dimensions and wall fills. No geometry was created.')
    scale=statistics.median(estimates)
    contours,hierarchy=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    polygons=[]
    if hierarchy is not None:
        for i,c in enumerate(contours):
            if hierarchy[0][i][3]!=-1 or cv2.contourArea(c)<300:continue
            component=np.zeros_like(mask);cv2.drawContours(component,[c],-1,255,-1)
            if cv2.distanceTransform(component,cv2.DIST_L2,3).max()<5:continue
            curve=cv2.approxPolyDP(c,1.2,True).reshape(-1,2)
            if len(curve)<3:continue
            outer=curve.tolist();holes=[]
            child=hierarchy[0][i][2]
            while child!=-1:
                hole=cv2.approxPolyDP(contours[child],1.2,True).reshape(-1,2)
                if cv2.contourArea(contours[child])>40:holes.append(hole.tolist())
                child=hierarchy[0][child][0]
            polygons.append({'outer':outer,'holes':holes})
    if not polygons:raise ValueError('No filled wall regions detected. This tracing mode supports solid grey walls in rendered plans.')
    variability=statistics.pstdev(estimates)/statistics.mean(estimates) if len(estimates)>1 else 0
    overlay=rgb.copy()
    for p in polygons:
        cv2.polylines(overlay,[np.array(r,np.int32) for r in [p['outer']]+p['holes']],True,(235,40,40),2)
    overlay_path=ROOT/(ident+'.trace-preview.png');Image.fromarray(overlay).save(overlay_path)
    report={'image_id':ident,'width_px':width,'height_px':height,'scale_mm_per_pixel':scale,'scale_variation':variability,'scale_evidence':evidence,'wall_regions':polygons,'status':'review_required','note':'Approximate raster tracing, not dimension-exact CAD. Grey furniture or annotations may be misclassified; inspect the red overlay. No hidden geometry or height is inferred.'}
    (ROOT/(ident+'.trace.json')).write_text(json.dumps(report),encoding='utf-8')
    return {'regions':len(polygons),'scale_mm_per_pixel':scale,'scale_variation':variability,'scale_evidence':evidence,'preview_url':'/trace-preview/'+ident,'note':report['note']}

def create(body):
    ident=body['id'];resolve(ident)
    report_path=ROOT/(ident+'.trace.json')
    if not report_path.exists():raise ValueError('Analyze and review the image trace first.')
    report=json.loads(report_path.read_text(encoding='utf-8'))
    if not body.get('reviewed'):raise ValueError('Review the trace overlay before creating geometry.')
    wall_height=float(body.get('height',0))
    if not math.isfinite(wall_height) or not 0<=wall_height<=20000:raise ValueError('Height must be between 0 and 20000 mm.')
    report['wall_height_mm']=wall_height
    report['test_only']=body.get('_test_only') is True
    job='TJ_Image_Trace_'+uuid.uuid4().hex[:10]
    output=str(Path(__file__).parent/'drawings'/f'{job}.3dm')
    script='''import Rhino,System,json
from System.Drawing import Color
r=REPORT
doc=Rhino.RhinoDoc.CreateHeadless(None) if r['test_only'] else __rhino_doc__
if r['test_only']:doc.ModelUnitSystem=Rhino.UnitSystem.Millimeters
if doc.ModelUnitSystem!=Rhino.UnitSystem.Millimeters:raise ValueError('Use a millimetre Rhino document.')
r=REPORT;job=JOB;scale=r['scale_mm_per_pixel'];height=r['height_px']
layer=Rhino.DocObjects.Layer();layer.Name=job;layer.Color=Color.FromArgb(225,70,50);li=doc.Layers.Add(layer)
ids=[];undo=doc.BeginUndoRecord('TJ image wall tracing')
try:
 out=Rhino.FileIO.File3dm();savedlayer=Rhino.DocObjects.Layer();savedlayer.Name=job;out.Layers.Add(savedlayer)
 for index,region in enumerate(r['wall_regions']):
  loops=[]
  for ring in [region['outer']]+region['holes']:
   points=[Rhino.Geometry.Point3d(x*scale,(height-y)*scale,0) for x,y in ring];points.append(points[0])
   curve=Rhino.Geometry.PolylineCurve(points)
   if not curve.IsValid or not curve.IsClosed:raise ValueError('Invalid traced boundary')
   loops.append(curve)
  geometry=[]
  if r['wall_height_mm']>0:
   faces=Rhino.Geometry.Brep.CreatePlanarBreps(loops,doc.ModelAbsoluteTolerance)
   if not faces:raise ValueError('Could not form wall region '+str(index))
   for face in faces:
    rail=Rhino.Geometry.LineCurve(Rhino.Geometry.Point3d.Origin,Rhino.Geometry.Point3d(0,0,r['wall_height_mm']))
    solid=face.Faces[0].CreateExtrusion(rail,True)
    if solid is None or not solid.IsValid or not solid.IsSolid:raise ValueError('Wall extrusion failed')
    geometry.append(solid)
  else:geometry=loops
  for shape in geometry:
   a=Rhino.DocObjects.ObjectAttributes();a.LayerIndex=li;a.Name=job+'_'+str(index)
   a.SetUserString('SourceImage',r['image_id']);a.SetUserString('Accuracy','Approximate raster trace; review required')
   a.SetUserString('Scale_mm_per_pixel',str(scale))
   a.SetUserString('Height_mm',str(r['wall_height_mm']));a.SetUserString('ElementType','Wall trace')
   ident=doc.Objects.Add(shape,a)
   if ident==System.Guid.Empty:raise ValueError('Failed to add trace curve')
   ids.append(ident);b=a.Duplicate();b.LayerIndex=0;out.Objects.Add(shape,b)
 if not ids:raise ValueError('No valid trace curves')
 if not out.Write(OUTPUT,8):raise ValueError('Could not save traced drawing')
 bounds=Rhino.Geometry.BoundingBox(Rhino.Geometry.Point3d(0,0,0),Rhino.Geometry.Point3d(r['width_px']*scale,height*scale,0))
 if doc.Views.ActiveView:doc.Views.ActiveView.ActiveViewport.SetProjection(Rhino.Display.DefinedViewportProjection.Perspective if r['wall_height_mm'] else Rhino.Display.DefinedViewportProjection.Top,'Image model',True)
 bounds=Rhino.Geometry.BoundingBox(bounds.Min,Rhino.Geometry.Point3d(bounds.Max.X,bounds.Max.Y,r['wall_height_mm']))
 if doc.Views.ActiveView:doc.Views.ActiveView.ActiveViewport.ZoomBoundingBox(bounds)
 doc.Views.Redraw()
 print(json.dumps({'created':len(ids),'valid':True,'saved':OUTPUT,'layer':job,'height_mm':r['wall_height_mm'],'all_closed_solids':bool(r['wall_height_mm']),'scope':'Approximate image wall reconstruction; door/window heights and BIM classification not reconstructed'}))
except:
 for ident in ids:doc.Objects.Delete(ident,True)
 raise
finally:
 doc.EndUndoRecord(undo)
 if r['test_only']:doc.Dispose()
'''.replace('REPORT',repr(report)).replace('JOB',repr(job)).replace('OUTPUT',repr(output))
    with RhinoBridge() as bridge:
        slots=unpack(bridge.call('list_slots',{}))
        if len(slots)!=1:raise ValueError('Choose one Rhino session.')
        result=unpack(bridge.call('run_python',{'slot':slots[0]['slotId'],'script':script}))
        if not isinstance(result,dict) or not result.get('valid'):raise RuntimeError(str(result))
        return result


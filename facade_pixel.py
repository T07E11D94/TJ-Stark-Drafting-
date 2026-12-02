"""Reviewable pixel traces for facade drafting; dimensions are supplied, never inferred."""
import json,math,re,uuid,hashlib
from pathlib import Path
from attachments import resolve
OUT=Path(__file__).resolve().parent/'drawings'
def number(v,lower,upper,field):
    if isinstance(v,bool):raise ValueError('Invalid '+field)
    try:n=float(v)
    except (TypeError,ValueError) as exc:raise ValueError('Enter '+field) from exc
    if not math.isfinite(n) or not lower<=n<=upper:raise ValueError(field+' out of range.')
    return n
def file_for(name):
    if not re.fullmatch(r'TJ_Facade_[a-f0-9]{12}\.3dm',name):raise ValueError('Unknown facade file.')
    p=OUT/name
    if not p.is_file():raise ValueError('Facade file not found.')
    return p

COLORS={'silhouette':(28,239,255),'skin':(255,211,25),'tower':(255,161,58),'opening':(255,100,183),'glazing':(76,239,115),'detail':(240,240,240)}
def shape(kind,points,closed=True):
    return dict(kind=kind,points=[[round(float(x),2),round(float(y),2)] for x,y in points],closed=closed)

def preview(body):
    import cv2 as cv,numpy as np
    from PIL import Image,ImageOps
    src=resolve(body.get('id'))
    if src.suffix not in ('.png','.jpg','.jpeg','.webp'):raise ValueError('Select an image.')
    with Image.open(src) as raw:
        if raw.width*raw.height>36_000_000:raise ValueError('Use an image under 36 megapixels.')
        im=ImageOps.exif_transpose(raw).convert('L')
    W,H=im.size
    im.thumbnail((1600,1600))
    g=np.array(im); sy=H/g.shape[0];sx=W/g.shape[1]
    guide=src.with_name(hashlib.sha256(src.read_bytes()).hexdigest()+'.facade-guide.json')
    paths=[]
    info=json.loads(guide.read_text()) if guide.exists() else {}
    if {'tower_roi','silhouette','outer','holes'}<=info.keys():
        roi=info['tower_roi'];outer=info['silhouette']
        paths=[shape('silhouette',outer),shape('skin',info['outer']),shape('tower',roi)]+[shape('opening',p) for p in info['holes']]
        mask=np.zeros(g.shape,np.uint8)
        cv.fillPoly(mask,[np.array([[round(x/sx),round(y/sy)] for x,y in roi],np.int32)],255)
        # Local contrast, not presumed story height or evenly spaced bays.
        base=cv.GaussianBlur(g,(15,17),0)
        dark=(g.astype(np.int16)<base.astype(np.int16)-10).astype(np.uint8)*255
        dark=cv.bitwise_and(dark,mask)
        contours,_=cv.findContours(dark,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
        candidates=[]
        for c in contours:
            x,y,w,h=cv.boundingRect(c); area=cv.contourArea(c)
            if w<4 or h<5 or w>23 or h>24 or not 13<=area<=330 or area/(w*h)<.37:continue
            pts=cv.approxPolyDP(c,.75,True).reshape(-1,2)
            if len(pts)>=3:candidates.append((y,x,shape('glazing',[(a*sx,b*sy) for a,b in pts])))
        paths.extend(entry[2] for entry in sorted(candidates,key=lambda k:k[:2]))
        note='Image-specific curved skin guide plus dark glazing contours detected from the image. Redraw any wrong or missing paths.'
    else:
        edges=cv.Canny(cv.GaussianBlur(g,(3,3),0),42,110)
        contours,_=cv.findContours(edges,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours,key=lambda c:cv.arcLength(c,False),reverse=True)[:230]:
            if cv.arcLength(c,False)<max(18,min(g.shape)*.025):break
            pts=cv.approxPolyDP(c,1.1,False).reshape(-1,2)
            if len(pts)>=2:paths.append(shape('detail',list(dict.fromkeys((x*sx,y*sy) for x,y in pts)),False))
        note='Raw edge candidates may include background and shadows. Draw the building silhouette, skin and openings; review individually before building.'
    return dict(width=W,height=H,paths=paths,note=note,image_url='/attachment/'+src.stem)

def validated(body,W,H):
    data=body.get('paths')
    if not isinstance(data,list) or len(data)>450:raise ValueError('Review up to 450 trace paths.')
    result=[];total=0
    for p in data:
        if not isinstance(p,dict) or p.get('kind') not in COLORS or not isinstance(p.get('points'),list) or len(p['points'])>500:
            raise ValueError('Invalid trace.')
        kind=p['kind'];closed=p.get('closed') is True
        if kind!='detail' and not closed:raise ValueError(kind+' must be a closed trace.')
        points=[]
        for xy in p['points']:
            if not isinstance(xy,list) or len(xy)!=2:raise ValueError('Invalid pixel point.')
            point=(number(xy[0],0,W-1,'pixel x'),number(xy[1],0,H-1,'pixel y'))
            if not points or points[-1]!=point:points.append(point)
        if closed and len(points)>1 and points[0]==points[-1]:points.pop()
        if len(set(points))<(3 if closed else 2):raise ValueError('Repeated or insufficient trace points.')
        if closed and abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points,points[1:]+points[:1])))<1:raise ValueError('A closed path must enclose an area.')
        total+=len(points)
        if total>30000:raise ValueError('Too many trace points.')
        result.append(dict(kind=kind,points=points,closed=closed))
    return result

def build(body, output_dir=None):
    import rhino3dm as r
    from PIL import Image,ImageOps,ImageDraw
    if body.get('reviewed') is not True:raise ValueError('Review the pixel overlay first.')
    src=resolve(body.get('id'))
    with Image.open(src) as im:
        if im.width*im.height>36_000_000:raise ValueError('Use an image under 36 megapixels.')
        W,H=ImageOps.exif_transpose(im).size
    paths=validated(body,W,H)
    by={k:[p['points'] for p in paths if p['kind']==k] for k in COLORS}
    if len(by['silhouette'])!=1:raise ValueError('Supply exactly one closed building silhouette.')
    if len(by['skin'])>1:raise ValueError('Use one continuous skin boundary for this builder.')
    dims=body.get('dimensions')
    if not isinstance(dims,dict):raise ValueError('Enter length, width and height in millimetres.')
    L,D,Z=[number(dims.get(k),100,2000000,k+' (mm)') for k in ('length','width','height')]
    s=by['silhouette'][0]; mnx=min(a[0] for a in s); mxx=max(a[0] for a in s); mny=min(a[1] for a in s); mxy=max(a[1] for a in s)
    if min(mxx-mnx,mxy-mny)<10:raise ValueError('Building silhouette is too small.')
    if any(x<mnx or x>mxx or y<mny or y>mxy for p in paths for x,y in p['points']):
        raise ValueError('A selected path extends beyond the silhouette bounds. Review or redraw it.')
    f=r.File3dm();f.Settings.ModelUnitSystem=r.UnitSystem.Millimeters
    f.Strings['TJ dimensions mm']=json.dumps({'length':L,'width':D,'height':Z})
    f.Strings['TJ trace']=json.dumps({'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'pixel_size':[W,H],'paths':paths},separators=(',',':'))
    f.Strings['TJ scope']='Pixel coordinates preserved on hidden reference layers. Three dimensions scale the concept envelope, not individual real-world distances. Curvature and depth are inferred, hidden elevations not surveyed. A cropped roof stays cropped in the trace.'
    pt=r.Point3d
    def layer(name,c,visible=True):
        a=r.Layer();a.Name=name;a.Color=(*c,255);a.Visible=visible;return f.Layers.Add(a)
    def attr(k,n):
        a=r.ObjectAttributes();a.LayerIndex=k;a.Name=n;return a
    def norm(x,y):return (x-mnx)/(mxx-mnx),(mxy-y)/(mxy-mny)
    def depth(u,v):return D*(.145*(1-v)*(max(0,min(1,u))**2)+.045*math.sin(math.pi*max(0,min(1,u)))**2)
    front_min=min(depth(*norm(x,y)) for x,y in s)
    def pos(x,y,inset=0):
        u,v=norm(x,y);return pt(u*L,max(0,depth(u,v)-front_min)+inset,v*Z)
    def curve(points,closed):
        return r.PolylineCurve(points+(points[:1] if closed else []))
    names={'silhouette':'Silhouette','skin':'Curved skin edge','tower':'Tower frontage','opening':'Opening','glazing':'Glazing bays','detail':'Details'}
    model_layers={k:layer('3D | '+names[k],(183,198,204) if k=='glazing' else (220,224,222)) for k in COLORS}
    pxlayers={k:layer('Pixel trace | '+names[k],COLORS[k],False) for k in COLORS}
    for i,p in enumerate(paths):
        k=p['kind'];pts=p['points'];n=names[k]+' %03d'%(i+1)
        off=D*.018 if k=='glazing' else 0
        f.Objects.AddCurve(curve([pos(x,y,off) for x,y in pts],p['closed']),attr(model_layers[k],n))
        f.Objects.AddCurve(curve([pt(x,H-1-y,0) for x,y in pts],p['closed']),attr(pxlayers[k],n+' | original pixels'))
    def shell(outer,holes,k,n,step,inset=0):
        xa=min(p[0] for p in outer);xb=max(p[0] for p in outer)
        ya=min(p[1] for p in outer);yb=max(p[1] for p in outer)
        if min(xb-xa,yb-ya)<1:return
        nx=max(2,math.ceil((xb-xa)/step));ny=max(2,math.ceil((yb-ya)/step))
        if nx*ny>110000:raise ValueError('Skin resolution exceeds the preview limit.')
        dx=(xb-xa)/nx;dy=(yb-ya)/ny
        mask=Image.new('1',(nx,ny));pen=ImageDraw.Draw(mask)
        remap=lambda P:[((x-xa)/dx-.5,(y-ya)/dy-.5) for x,y in P]
        pen.polygon(remap(outer),fill=1)
        for h in holes:pen.polygon(remap(h),fill=0)
        pix=mask.load();m=r.Mesh();ids={}
        def idx(i,j):
            if (i,j) not in ids:
                q=pos(xa+i*dx,ya+j*dy,inset);ids[i,j]=len(m.Vertices);m.Vertices.Add(q.X,q.Y,q.Z)
            return ids[i,j]
        for j in range(ny):
            for i in range(nx):
                if pix[i,j]:m.Faces.AddFace(idx(i,j),idx(i+1,j),idx(i+1,j+1),idx(i,j+1))
        if not len(m.Faces):return
        m.Normals.ComputeNormals();m.Compact()
        if not m.IsValid:raise RuntimeError(n+' is invalid.')
        f.Objects.AddMesh(m,attr(k,n))
    if by['skin']:
        q=by['skin'][0]; step=max(1.5,math.sqrt((max(x for x,y in q)-min(x for x,y in q))*(max(y for x,y in q)-min(y for x,y in q))/85000))
        shell(q,by['opening'],model_layers['skin'],'Curved facade with traced cutouts',step)
    for i,p in enumerate(by['tower']):
        shell(p,by['glazing'],model_layers['tower'],'Curved tower skin around glazing',max(1.4,min(W,H)/650))
    for i,p in enumerate(by['glazing']):
        shell(p,[],model_layers['glazing'],'Recessed glazing %03d'%(i+1),max(1,min(W,H)/1200),D*.018)
    # Curved rear volume is a separate, explicitly inferred surface, never a traced elevation.
    back=layer('Inferred | rear return and envelope',(144,158,164))
    srf=r.NurbsSurface.Create(3,False,3,2,5,2)
    for i,k in enumerate([0,.12,.5,.88,1.]):
        for j,v in enumerate([0.,1.]):
            srf.Points[i,j]=r.Point4d(k*L,D*(.14,.82,1.33,.82,.14)[i],v*Z,1.)
    srf.KnotsU.CreateUniformKnots(1.);srf.KnotsV.CreateUniformKnots(1.)
    b=srf.GetBoundingBox()
    if not srf.IsValid or b.Max.Y<=0:raise RuntimeError('Curved rear return is invalid.')
    srf.Transform(r.Transform.Scale(r.Plane.WorldXY(),1.,D/b.Max.Y,1.))
    f.Objects.AddSurface(srf,attr(back,'Inferred curved rear return; not reconstructed'))
    dest=OUT if output_dir is None else output_dir
    dest.mkdir(exist_ok=True);name='TJ_Facade_'+uuid.uuid4().hex[:12]+'.3dm';out=dest/name
    if not f.Write(str(out),8):raise RuntimeError('Unable to write the Rhino file.')
    checked=r.File3dm.Read(str(out))
    if not checked or len(checked.Objects)!=len(f.Objects) or not all(o.Geometry.IsValid for o in checked.Objects):
        raise RuntimeError('The saved Rhino file did not validate.')
    bounds=r.BoundingBox(r.Point3d(0,0,0),r.Point3d(0,0,0))
    for ob in checked.Objects:
        if checked.Layers[ob.Attributes.LayerIndex].Visible:bounds=r.BoundingBox.Union(bounds,ob.Geometry.GetBoundingBox())
    spans=[bounds.Max.X-bounds.Min.X,bounds.Max.Y-bounds.Min.Y,bounds.Max.Z-bounds.Min.Z]
    if any(abs(a-b)>.06 for a,b in zip(spans,(L,D,Z))):raise RuntimeError('Saved exterior bounds do not match the three supplied dimensions.')
    return dict(name=name,path=str(out),download_url='/facade-model/'+name,objects=len(checked.Objects),paths=len(paths),bounds_mm=spans)

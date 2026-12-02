"""Send a reviewed facade to an explicitly selected live Rhino document."""
from pathlib import Path
from tempfile import TemporaryDirectory
from drafting import RhinoBridge,unpack
from facade_pixel import build

INFO="""import json
d=__rhino_doc__
print(json.dumps(dict(serial=int(d.RuntimeSerialNumber),name=d.Name or 'Untitled',units=str(d.ModelUnitSystem))))
"""
IMPORT=r'''
import json, Rhino, System, System.Drawing, uuid
def add_reviewed(doc,path,expected):
    if int(doc.RuntimeSerialNumber)!=expected:
        raise ValueError("The active Rhino drawing changed. Refresh document selection.")
    data=Rhino.FileIO.File3dm.Read(path)
    if not data:
        raise ValueError("Unable to read the reviewed facade.")
    units=doc.ModelUnitSystem
    if str(units) in ("None","CustomUnits","Unset"):
        raise ValueError("Set standard Rhino model units before drafting.")
    scale=Rhino.RhinoMath.UnitScale(data.Settings.ModelUnitSystem,units)
    if not scale>0:
        raise ValueError("Unsupported unit conversion.")
    tx=Rhino.Geometry.Transform.Scale(Rhino.Geometry.Point3d.Origin,scale)
    layers={int(L.Index):L for L in data.Layers if L.IsVisible}
    geometry=[]
    for o in data.Objects:
        i=int(o.Attributes.LayerIndex)
        if i not in layers:
            continue
        g=o.Geometry.Duplicate()
        if not g or not g.Transform(tx) or not g.IsValid:
            raise ValueError("The reviewed model contains invalid geometry.")
        geometry.append((i,g,o.Attributes.Name))
    if not geometry:
        raise ValueError("No visible facade geometry was produced.")
    added=[]; created=[]
    root=Rhino.DocObjects.Layer()
    root.Name="TJ Facade "+uuid.uuid4().hex[:8]
    undo=doc.BeginUndoRecord("TJ Stark - Add reviewed facade")
    try:
        rootIndex=doc.Layers.Add(root)
        if rootIndex<0:
            raise RuntimeError("Could not create a TJ Facade layer.")
        created.append(rootIndex)
        rootId=doc.Layers[rootIndex].Id
        lut={}
        bounds=Rhino.Geometry.BoundingBox.Empty
        for i,geo,name in geometry:
            if i not in lut:
                L=Rhino.DocObjects.Layer()
                L.Name=layers[i].Name.replace("|","-")
                L.ParentLayerId=rootId; L.Color=layers[i].Color
                j=doc.Layers.Add(L)
                if j<0:
                    raise RuntimeError("Could not create the facade component layer.")
                lut[i]=j
                created.append(j)
            attr=Rhino.DocObjects.ObjectAttributes()
            attr.LayerIndex=lut[i];attr.Name=name or "TJ Facade"
            oid=doc.Objects.Add(geo,attr)
            if oid==System.Guid.Empty:
                raise RuntimeError("Rhino rejected a facade object.")
            added.append(oid)
            bounds.Union(geo.GetBoundingBox(True))
        if any(doc.Objects.FindId(oid) is None or not doc.Objects.FindId(oid).Geometry.IsValid for oid in added):
            raise RuntimeError("Facade objects did not pass the Rhino check.")
    except Exception:
        for oid in reversed(added):
            doc.Objects.Delete(oid,True)
        for i in reversed(created):
            doc.Layers.Delete(i,True)
        raise
    finally:
        if undo:
            doc.EndUndoRecord(undo)
    if not doc.IsHeadless:
        if doc.Objects.Count==len(added) and doc.Views.ActiveView:
            doc.Views.ActiveView.ActiveViewport.ZoomBoundingBox(bounds)
        doc.Views.Redraw()
    return dict(added=len(added),layer=root.Name,document=doc.Name or "Untitled",units=str(units))
'''
def slots():
    with RhinoBridge() as b:
        live=unpack(b.call('list_slots',{}))
        docs=[]
        for s in live:
            try:
                d=unpack(b.call('run_python',{'slot':s['slotId'],'script':INFO}))
                if isinstance(d,dict) and isinstance(d.get('serial'),int):
                    docs.append(dict(d,slot=s['slotId']))
            except Exception:
                continue
        return {'documents':docs}

def draft(body):
    if body.get('reviewed') is not True:raise ValueError('Review the trace before drafting.')
    slot=body.get('slot');serial=body.get('serial')
    if not isinstance(slot,str) or not slot or type(serial) is not int or serial<=0:
        raise ValueError('Select the open Rhino drawing before drafting.')
    with RhinoBridge() as b:
        live=unpack(b.call('list_slots',{}))
        if not any(d['slotId']==slot for d in live):raise ValueError('The selected Rhino session is no longer connected.')
        target=unpack(b.call('run_python',{'slot':slot,'script':INFO}))
        if target.get('serial')!=serial:raise ValueError('The active drawing changed. Recheck the target.')
        with TemporaryDirectory(prefix='tj_facade_') as temp:
            product=build(body, output_dir=Path(temp))
            code=IMPORT+"\nprint(json.dumps(add_reviewed(__rhino_doc__,%r,%d)))"%(product['path'],serial)
            result=unpack(b.call('run_python',{'slot':slot,'script':code}))
            if not isinstance(result,dict) or not result.get('added'):
                raise RuntimeError('Rhino could not confirm the import: '+str(result))
            return result

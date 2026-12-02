"""List saved TJ façade files without opening or modifying them."""
import re
from pathlib import Path
_ROOT=Path.home()/'Downloads'
_NAME=re.compile(r'TJ_Facade_(?:[a-f0-9]{12}|In_Drawing(?:_\d{8}_\d{6})?|Podium_Refined|Full_Exterior_R4|ReferenceFit_R3)(?: \(\d+\))?\.3dm',re.I)

def model_path(name):
    if not isinstance(name,str) or not _NAME.fullmatch(name):
        raise ValueError('Select a saved TJ façade file.')
    root=_ROOT.resolve()
    p=root/name
    if p.is_symlink() or p.resolve().parent!=root or not p.is_file():
        raise ValueError('That façade file is no longer in Downloads.')
    with p.open('rb') as f:
        if not f.read(24).startswith(b'3D Geometry File Format'):
            raise ValueError('The copy is incomplete or not a Rhino file.')
    return p

def saved_downloads():
    rows=[]
    for found in _ROOT.glob('TJ_Facade_*.3dm'):
        try:
            p=model_path(found.name)
            rows.append((p.stat().st_mtime,dict(name=p.name,path=str(p))))
        except (ValueError,OSError):
            continue
    rows.sort(key=lambda r:r[0],reverse=True)
    return {'files':[r[1] for r in rows[:24]]}

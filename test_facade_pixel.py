import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
import rhino3dm as r
import facade_pixel as f
class FacadeTraceTest(unittest.TestCase):
    def run_trace(self,dimensions,reviewed=True):
        return f.build({'id':'example','reviewed':reviewed,'dimensions':dimensions,'paths':[
            f.shape('silhouette',[(20,10),(220,10),(220,190),(20,190)]),
            f.shape('skin',[(20,10),(123,40),(130,180),(20,190)]),
            f.shape('opening',[(40,90),(75,80),(80,110),(55,119)]),
            f.shape('tower',[(120,10),(220,10),(220,189),(130,185)]),
            f.shape('glazing',[(143,60),(194,60),(194,89),(143,89)])]})
    def test_preview_and_model(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'facade.png'; im=Image.new('L',(250,210),230)
            ImageDraw.Draw(im).rectangle((20,10,221,191),fill=70);im.save(p)
            with patch.object(f,'resolve',return_value=p),patch.object(f,'OUT',Path(d)):
                preview=f.preview({'id':'test'})
                self.assertEqual((preview['width'],preview['height']),(250,210))
                self.assertTrue(preview['paths'])
                with self.assertRaises(ValueError):self.run_trace({'length':10000,'width':4500})
                with self.assertRaises(ValueError):self.run_trace({'length':10000,'width':4500,'height':9000},False)
                result=self.run_trace({'length':10000,'width':4500,'height':9000})
                self.assertEqual(result['paths'],5)
                self.assertEqual([round(x,3) for x in result['bounds_mm']],[10000,4500,9000])
                model=r.File3dm.Read(result['path'])
                self.assertEqual(model.Settings.ModelUnitSystem,r.UnitSystem.Millimeters)
                self.assertTrue(all(o.Geometry.IsValid for o in model.Objects))
                self.assertEqual(sum(not model.Layers[o.Attributes.LayerIndex].Visible for o in model.Objects),5)
                self.assertTrue(any(o.Geometry.ObjectType==r.ObjectType.Surface for o in model.Objects))
if __name__=='__main__':unittest.main()

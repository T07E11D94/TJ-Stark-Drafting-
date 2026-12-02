using Eto.Forms;
using Eto.Drawing;
using System.Runtime.InteropServices;
using Rhino;
using Microsoft.Web.WebView2.Core;

namespace TJDraftsman;

[Guid("E2190FF7-97AB-4C6F-8945-CCAEF8876AFB")]
public sealed class DockedChatPanel : Panel
{
 public DockedChatPanel()
 {
  BackgroundColor=Color.FromArgb(28,29,34);
  var import=new Button{Text="Import CAD"};
  var refresh=new Button{Text="Reconnect"};
  var web=new WebView{BrowserContextMenuEnabled=false};
  CoreWebView2? panelBrowser=null;
  void KeepDownloadsInPanel()
  {
   // Use only the browser owned by this panel, not Rhino's other WebViews.
   var native=(web.Handler as Eto.IControlObjectSource)?.ControlObject;
   var core=native?.GetType().GetProperty("CoreWebView2")?.GetValue(native) as CoreWebView2;
   if(core==null)return;
   if(!ReferenceEquals(panelBrowser,core))
   {
    panelBrowser=core;
    core.DownloadStarting+=(_,e)=>e.Handled=true;
    core.IsDefaultDownloadDialogOpenChanged+=(_,_)=>{
     if(core.IsDefaultDownloadDialogOpen)core.CloseDefaultDownloadDialog();
    };
   }
   if(core.IsDefaultDownloadDialogOpen)core.CloseDefaultDownloadDialog();
  }
  web.DocumentLoaded+=(_,_)=>KeepDownloadsInPanel();
  web.OpenNewWindow+=(_,e)=>e.Cancel=true;
  web.Url=new Uri("http://127.0.0.1:8795/panel");
  refresh.Click+=(_,_)=>{
   KeepDownloadsInPanel();
   web.Url=new Uri("http://127.0.0.1:8795/panel?reload="+DateTime.UtcNow.Ticks);
  };
  import.Click+=(_,_)=>{
   var picker=new OpenFileDialog{Title="Import a CAD drawing",CheckFileExists=true};
   picker.Filters.Add(new FileFilter("DWG / DXF",".dwg",".dxf"));
   if(picker.ShowDialog(this)!=DialogResult.Ok)return;
   var doc=RhinoDoc.ActiveDoc;if(doc==null)return;
   if(MessageBox.Show(this,"Add this drawing to the active Rhino document? Existing geometry remains.",MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
   uint undo=doc.BeginUndoRecord("TJ CAD import");
   try{var options=new Rhino.FileIO.FileDwgReadOptions{ImportUnreferencedLayers=false,ImportUnreferencedBlocks=false};if(!Rhino.FileIO.FileDwg.Read(picker.FileName,doc,options))MessageBox.Show(this,"CAD import failed. See Rhino command history.");doc.Views.Redraw();}
   catch(Exception e){MessageBox.Show(this,e.Message);}
   finally{doc.EndUndoRecord(undo);}
  };
  var top=new StackLayout{Orientation=Orientation.Horizontal,Padding=6,Spacing=6,Items={import,refresh}};
  var layout=new DynamicLayout{Padding=0,Spacing=Size.Empty};
  layout.AddRow(top);layout.Add(web,true,true);Content=layout;
 }
}

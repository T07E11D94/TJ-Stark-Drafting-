using System.Diagnostics;
using System.Runtime.InteropServices;
using Eto.Forms;
using Rhino;
using Rhino.Commands;
using Rhino.PlugIns;

[assembly: Guid("8E623B24-955A-48D2-8FF4-C20D43FB0653")]
namespace TJDraftsman;

[Guid("8E623B24-955A-48D2-8FF4-C20D43FB0653")]
public sealed class DraftsmanPlugin : PlugIn {
 protected override LoadReturnCode OnLoad(ref string errorMessage) {
  Rhino.UI.Panels.RegisterPanel(this,typeof(DockedChatPanel),"TJ-STARK DRAFTING",null);
  return LoadReturnCode.Success;
 }
}

[Guid("6E8824F2-5E05-4898-96BB-605C0068DC21")]
public sealed class DraftsmanCommand : Rhino.Commands.Command
{
 public override string EnglishName => "TJStarkDrafting";
 private static Form? window;
 protected override Result RunCommand(RhinoDoc doc, RunMode mode)
 {
  Rhino.UI.Panels.OpenPanel(typeof(DockedChatPanel));
  return Result.Success;
 }
 private Result LegacyLauncher(RhinoDoc doc,RunMode mode)
 {
  if(window != null) { window.Visible=true; window.Focus(); return Result.Success; }
  var status=new Label{Text="Local AI only. Revit is untouched."};
  var open=new Button{Text="Open local drafting and voice assistant"};
  var import=new Button{Text="Import CAD into this Rhino document"};
  var source=new TextArea{ReadOnly=true,Height=140,Text="Import DWG/DXF into a separate Rhino document when starting a project. Original CAD files are not overwritten. Rhino can omit unsupported OLE objects; inspect the command history and source schedules.\n\nThe local assistant currently creates rectangular room plans. General CAD-to-BIM conversion is not implemented."};
  open.Click+=(_,_)=>{
   try { Process.Start(new ProcessStartInfo("http://127.0.0.1:8795/"){UseShellExecute=true}); status.Text="Assistant opened in your browser. Use START.bat if its server is stopped."; }
   catch(Exception ex){status.Text=ex.Message;}
  };
  import.Click+=(_,_)=>{
   var dialog=new OpenFileDialog{Title="Choose a CAD plan",CheckFileExists=true};
   dialog.Filters.Add(new FileFilter("CAD drawings",".dwg",".dxf"));
   if(dialog.ShowDialog(window)!=DialogResult.Ok)return;
   var active=RhinoDoc.ActiveDoc;
   if(active==null){status.Text="No active Rhino document.";return;}
   if(MessageBox.Show(window,"Import this CAD file into the active Rhino document? Existing geometry will remain.",MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
   uint serial=active.RuntimeSerialNumber;
   RhinoApp.InvokeOnUiThread((Action)(()=>{
    var target=RhinoDoc.FromRuntimeSerialNumber(serial);
    if(target==null)return;
    uint undo=target.BeginUndoRecord("TJ CAD import");
    try { bool ok=target.Import(dialog.FileName); target.Views.Redraw(); status.Text=ok?"CAD imported. Review units, layers and importer warnings before modelling.":"Import failed. See Rhino command history."; }
    catch(Exception ex){status.Text=ex.Message;}
    finally{target.EndUndoRecord(undo);}
   }));
  };
  var layout=new DynamicLayout{Padding=12,Spacing=new Eto.Drawing.Size(8,8)};
  layout.AddRow(new Label{Text="TJ Local Draftsman — Rhino 8"});layout.AddRow(open);layout.AddRow(import);layout.AddRow(source);layout.AddRow(status);
  window=new Form{Title="TJ Local Draftsman",ClientSize=new Eto.Drawing.Size(610,350),Content=layout};
  window.Closed+=(_,_)=>window=null;
  window.Show();
  return Result.Success;
 }
}

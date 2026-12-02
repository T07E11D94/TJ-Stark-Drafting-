using System.Runtime.InteropServices;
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
 protected override Result RunCommand(RhinoDoc doc, RunMode mode)
 {
  Rhino.UI.Panels.OpenPanel(typeof(DockedChatPanel));
  return Result.Success;
 }
}

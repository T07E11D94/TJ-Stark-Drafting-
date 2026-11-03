import Rhino, System, Eto
import System.Net
from System.Diagnostics import Process,ProcessStartInfo,ProcessWindowStyle
import os
root=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
 request=System.Net.WebRequest.Create('http://127.0.0.1:8795/panel');request.Timeout=700
 response=request.GetResponse();response.Close()
except:
 start=ProcessStartInfo(os.environ.get('TJ_PYTHON_EXE','python'),'app.py')
 start.WorkingDirectory=root;start.UseShellExecute=False;start.CreateNoWindow=True;start.WindowStyle=ProcessWindowStyle.Hidden
 Process.Start(start)
for window in list(Eto.Forms.Application.Instance.Windows):
 if window.Title == 'TJ Local Draftsman': window.Close()
macro='! _-RunPythonScript "'+root+r'\RhinoPlugin\OPEN_CHAT.py'+'"'
for name in ('TJDraftsman','TJChat','TJStarkDrafting'):
 Rhino.ApplicationSettings.CommandAliasList.SetMacro(name,macro) if Rhino.ApplicationSettings.CommandAliasList.IsAlias(name) else Rhino.ApplicationSettings.CommandAliasList.Add(name,macro)
if Rhino.PlugIns.PlugIn.Find(System.Guid('8E623B24-955A-48D2-8FF4-C20D43FB0653')) is None:
 Rhino.PlugIns.PlugIn.LoadPlugIn(root+r'\RhinoPlugin\release-stark\TJLocalChat.rhp')
ident=System.Guid('E2190FF7-97AB-4C6F-8945-CCAEF8876AFB')
Rhino.UI.Panels.OpenPanel(ident)
panel=Rhino.UI.Panels.GetPanel(ident)
if panel and panel.ParentWindow:panel.ParentWindow.Title='TJ-STARK DRAFTING'
import scriptcontext
if 'tj_legacy_redirect' not in scriptcontext.sticky:
 def redirect_legacy(sender,args):
  if args.CommandEnglishName == 'TJDraftsman':
   for window in list(Eto.Forms.Application.Instance.Windows):
    if window.Title == 'TJ Local Draftsman':window.Close()
   Rhino.UI.Panels.OpenPanel(ident)
 scriptcontext.sticky['tj_legacy_redirect']=redirect_legacy
 Rhino.Commands.Command.EndCommand += redirect_legacy

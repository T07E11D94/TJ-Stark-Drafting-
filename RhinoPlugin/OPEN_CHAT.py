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
aliases=Rhino.ApplicationSettings.CommandAliasList
for name in ('TJDraftsman','TJChat','TJLocalChat'):
 if aliases.IsAlias(name) and 'OPEN_CHAT.py' in aliases.GetMacro(name):
  aliases.Delete(name)
name='TJStarkDrafting'
if aliases.IsAlias(name):
 aliases.SetMacro(name,macro)
else:
 aliases.Add(name,macro)
if Rhino.PlugIns.PlugIn.Find(System.Guid('8E623B24-955A-48D2-8FF4-C20D43FB0653')) is None:
 Rhino.PlugIns.PlugIn.LoadPlugIn(root+r'\RhinoPlugin\release-stark\TJLocalChat.rhp')
ident=System.Guid('E2190FF7-97AB-4C6F-8945-CCAEF8876AFB')
Rhino.UI.Panels.OpenPanel(ident)
panel=Rhino.UI.Panels.GetPanel(ident)
if panel and panel.ParentWindow:panel.ParentWindow.Title='TJ-STARK DRAFTING'

import scriptcontext
old_redirect=scriptcontext.sticky.pop('tj_legacy_redirect',None)
if old_redirect is not None:
 Rhino.Commands.Command.EndCommand -= old_redirect

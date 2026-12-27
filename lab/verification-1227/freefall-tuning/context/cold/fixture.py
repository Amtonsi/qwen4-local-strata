from serve import shared_runtime as rt,library,magnitude_bridge as bridge
from pathlib import Path
import sys
z=Path(__file__).parent
library._shared=library.Library(z/'test-library.sqlite3')
rt.SharedEngine.status=lambda self: 'loaded'
rt.SharedEngine.load=lambda *args,**kw: None
rt.SharedEngine.change=lambda *args,**kw: {'ok':False}
bridge.mcp_status_payload=lambda:{'servers':[],'tools':0}
rt.serve_shared(bridge,18085)

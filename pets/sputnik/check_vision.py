import sys
from pathlib import Path
if len(sys.argv)!=2:raise SystemExit("Pass the desktop pet installation folder")
sys.argv[1]=str(Path(sys.argv[1]).resolve())
sys.path.insert(0,str(Path(sys.argv[1])/"desk-engine"))
import base64,io,time
from PIL import Image,ImageDraw
def fixture(n):
 im=Image.new('RGB',(448,256),'white')
 draw=ImageDraw.Draw(im)
 draw.ellipse((50,70,155,175), fill=n[0])
 draw.rectangle((272,65,390,183), fill=n[1])
 b=io.BytesIO();im.save(b,'PNG')
 return base64.b64encode(b.getvalue()).decode()
import runpy
v=runpy.run_path("src-tauri/src/workspace.py")
start=time.time()
text=v["vision"](dict(file=fixture(("red","blue")),question="Что за две фигуры на изображении? Назови форму и цвет каждой слева направо."))
print("seconds",round(time.time()-start,1),"identified",["красн" in text.lower(),"круг" in text.lower(),"син" in text.lower(),"квадрат" in text.lower()],len(text))
assert all(w in text.lower() for w in ("красн","круг","син","квадрат")), "Check the shape and color description"

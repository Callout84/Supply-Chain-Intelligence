"""Capa editorial original (1600×900) usando imagem do dashboard validado."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]
im=Image.new("RGB",(1600,900),"#060B14")
d=ImageDraw.Draw(im)
bg,panel,border,cyan,muted,white="#060B14","#0B1728","#245468","#22D3EE","#94A3B8","#F8FAFC"
def font(size,bold=False):
    fonts=[Path("/usr/share/fonts/truetype/dejavu")/("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),Path("/usr/share/fonts/truetype/liberation2")/("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf")]
    return next((ImageFont.truetype(str(p),size) for p in fonts if p.exists()),ImageFont.load_default(size=size))
def text(x,y,s,size,color=white,bold=False):
    d.text((x,y),s,font=font(size,bold),fill=color)
for x in range(24,1600,60): d.line((x,0,x,900),fill="#0D1626")
for y in range(0,900,60): d.line((0,y,1600,y),fill="#0D1626")
d.rounded_rectangle((50,43,1550,856),radius=28,fill=bg,outline=border,width=2)
d.rounded_rectangle((91,82,147,138),radius=12,fill="#102A43",outline=cyan,width=2)
for pts in [[(106,110),(118,98),(132,110),(118,122),(106,110)],[(106,117),(118,129),(132,117)]]:
    d.line(pts,fill=cyan,width=3,joint="curve")
text(164,83,"FUTURE INTELLIGENCE",24,cyan,True)
text(164,116,"FUTURISTIC CONTROL CENTER • V2.0",15,muted,True)
d.line((92,160,1507,160),fill=border,width=2)
text(88,205,"SUPPLY",93,white,True)
text(88,307,"CHAIN",93,white,True)
text(88,410,"INTELLIGENCE",65,cyan,True)
text(92,514,"Centro de comando logístico",26,white,True)
text(92,561,"Rotas simuladas, estoques e decisões",20,muted)
text(92,592,"Simulação educacional • Brasil",20,muted)
d.rounded_rectangle((92,650,540,692),radius=21,fill="#102A43",outline=cyan)
text(108,659,"2023–2026  |  PROJEÇÕES EXPERIMENTAIS",15,cyan,True)
text(92,735,"HEWERSON FRANCELINO",24,white,True)
text(92,770,"Estudante de Data Science • IA como apoio",17,muted)
# screenshot card; crop only outer width/height by aspect preservation, no invented dashboard
scr=Image.open(ROOT/"assets/qa-desktop.png").convert("RGB")
scr.thumbnail((790,470),Image.Resampling.LANCZOS)
left,top=710,242
d.rounded_rectangle((left-12,top-12,left+802,top+scr.height+12),radius=16,fill=panel,outline=border,width=2)
im.paste(scr,(left+(790-scr.width)//2,top))
text(710,192,"CONTROL CENTER • INTERFACE VALIDADA",18,cyan,True)
text(710,top+scr.height+32,"24 produtos fictícios  |  5 CDs  |  27 UFs",19,white,True)
text(710,top+scr.height+62,"Operações simuladas; não é rastreamento em tempo real.",15,muted)
d.line((92,814,1507,814),fill=border,width=1)
text(92,826,"SUPPLY CHAIN INTELLIGENCE" ,14,muted,True)
text(1305,826,"V2.0 • EDUCACIONAL",14,muted,True)
im.save(ROOT/"assets/cover.png",optimize=True)

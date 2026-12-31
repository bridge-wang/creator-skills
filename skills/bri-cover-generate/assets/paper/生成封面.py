"""Four-ratio paper layout for the opinion cover renderer."""
import unicodedata
import math
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from PIL import Image as I, ImageDraw as D, ImageEnhance as E, ImageFilter as G

from render import ASSETS, load_style, font, line_mask, title_safe_box, check_title_boxes, verify_assets

W,H=1440,1920
TEAR=1104  # 撕纸中心基准。不得按文案长度、人物或符号重新计算。
# 仅压缩上一版笔触底部留白的 20%，保留整条笔触形状。
BOTTOM_GAP=147
LINE_GAP={1:0,2:28,3:16}
PAPER,INK,RED='#F8F8F3','#121113','#FC3324'
L=I.Resampling.LANCZOS
STYLE=load_style()
SAFE=next(v for v in STYLE['variants'] if v['ratio']=='3x4')
SYMBOLS=('箭头','演示','问号','对话')
POSITIONS=((76,32,253,160),(423,27,197,196),(990,49,221,112),(1304,75,262,96),
           (210,345,237,205),(41,620,182,244),(1155,334,213,85),(1377,550,251,62),
           (1192,738,185,40),(44,1002,171,250),(1365,1026,244,44))

def cover_text(raw):
    """所有标题共用此入口。仅清理上图文案，原始稿件不变。"""
    lines=[]
    for line in raw.splitlines():
        clean=''.join(c for c in line if not unicodedata.category(c).startswith('P')
                      and c not in '～~｜|﹏﹋﹌｀`＇＜＞<>\ufe0e\ufe0f').strip()
        if clean:lines.append(clean)
    if not lines:raise ValueError('去掉标点后没有可显示的封面文字。')
    return '\n'.join(lines)

def mask(s,tracking=.052):
    return line_mask(s,font(280),dict(STYLE,letter_spacing_em=tracking,cjk_latin_extra_spacing_em=.035))

def title_layout(title):
    """按墨迹的外接矩形对齐。锚点取撕纸基线和红笔触上沿之间的中点。"""
    title=cover_text(title)
    rows=title.splitlines()
    count=len(rows)
    if count>3:
        raise ValueError('标题最多三行。请保留原文重新断行，不加第四行。')
    if not rows or not all(rows):
        raise ValueError('请去掉空行，保留一至三行可见文字。')
    if any(len(s)>60 for s in rows):
        raise ValueError('单行文字过长，请按原文换行。')
    verify_assets(STYLE,rows+['?'])
    # 先定同一对边界，再用每行实际轮廓的宽高比求字号。保持字形比例。
    masks=type_masks(title)
    mark=brush()
    start=TEAR
    stop=H-BOTTOM_GAP-mark.height
    center2=start+stop
    left,top,right,bottom=title_safe_box(SAFE)
    max_height=min(stop-start,center2-2*top,2*bottom-center2)
    l,_,r,_=mark.getbbox()
    half_width=min(W//2-max(l,left),min(r,right)-W//2)
    gap=LINE_GAP[count]
    # 如整块太高，共同向内收两端。每次左右各收 1 px，不单独截短某行。
    for width in range(2*half_width,0,-2):
        heights=[round(width*m.height/m.width) for m in masks]
        block=sum(heights)+gap*(count-1)
        if block<=max_height:
            break
    else:
        raise ValueError('标题超出可用高度，请重新断行。')
    # 处理半像素取整，在最大行上补偿 1 px，使上下留白严格相同。
    if (center2-block)%2:
        delta=1 if block<max_height else -1
        heights[heights.index(max(heights))]+=delta
        block+=delta
    if min(heights)<({1:94,2:86,3:78}[count]):
        i=heights.index(min(heights))
        raise ValueError(f'第 {i+1} 行「{rows[i]}」等宽后字太小。请重新断行，让各行长度更接近，最多三行。')
    x=(W-width)//2
    y=(center2-block)//2
    layout=[]
    for m,h in zip(masks,heights):
        layout.append((x,y,m.resize((width,h),L)))
        y+=h+gap
    boxes=[dict(ink_box=[x,y,x+m.width,y+m.height]) for x,y,m in layout]
    check_title_boxes(boxes,SAFE)
    if boxes[0]['ink_box'][1]-start != stop-boxes[-1]['ink_box'][3]:
        raise ValueError('标题上下间距不相等。')
    return layout

def paint(a,m,color,x=0,y=0):
    a.paste(color,(x,y,x+m.width,y+m.height),m)

def custom_symbol(path):
    if str(path) in ('爱心','奖杯'):
        path=Path(__file__).with_name('符号')/(str(path)+'.png')
    if path.suffix.lower()!='.png'  or not path.is_file():
        raise ValueError('图案请选择箭头、演示、问号、对话、爱心、奖杯，或输入透明底 PNG 的路径。')
    with I.open(path) as source:
        alpha=source.convert('RGBA').getchannel('A')
    if alpha.getextrema()[0]>10 or alpha.getextrema()[1]<120:
        raise ValueError('自定义符号需要透明背景和清楚的主体轮廓。')
    alpha=alpha.crop(alpha.getbbox())
    if max(alpha.size)>2*min(alpha.size):
        raise ValueError('符号太细长，建议简化成接近方形的轮廓。')
    return alpha

def motif(kind,size,angle,color,stroke=None):
    p=I.new('RGBA',(420,420))
    dr=D.Draw(p)
    if kind=='箭头':
        p=I.new('RGBA',(400,560))
        dr=D.Draw(p)
        pts=[(49,43),(365,351),(218,351),(291,489),(195,535),(126,389),(39,499)]
        dr.polygon(pts,color)
        if stroke:dr.line(pts+[pts[0]],stroke,width=18,joint='curve')
    elif kind=='演示':
        dr.rounded_rectangle((33,45,387,294),28,color,stroke,12)
        dr.rectangle((192,294,228,343),color)
        dr.rounded_rectangle((90,340,330,372),10,color)
        dr.polygon([(163,108),(163,232),(272,170)],PAPER)
    elif kind=='问号':
        m=mask('?')
        m=m.resize((round(348*m.width/m.height),348),L)
        if stroke:paint(p,m.filter(G.MaxFilter(11)),stroke,(420-m.width)//2,36)
        paint(p,m,color,(420-m.width)//2,31)
    elif kind=='对话':
        dr.rounded_rectangle((18,40,402,306),90,color,stroke,12)
        dr.polygon([(85,277),(195,274),(83,377)],color)
        for x in [120,210,300]:dr.ellipse((x-22,155,x+22,199),PAPER)
    elif isinstance(kind,I.Image):
        scale=380/max(kind.size)
        m=kind.resize(tuple(round(dim*scale) for dim in kind.size),L)
        xy=((420-m.width)//2,(420-m.height)//2)
        if stroke:
            full=I.new('L',p.size)
            full.paste(m,xy)
            paint(p,full.filter(G.MaxFilter(23)),stroke)
        paint(p,m,color,*xy)
    else:raise ValueError('请从现有图案中选一类。')
    p=p.rotate(angle if kind=='箭头' else angle%50-25,I.Resampling.BICUBIC,expand=True)
    p=p.crop(p.getbbox())
    p.thumbnail((size,size),L)
    return p

# 同几何、同一抠图。按脸框内 7 个区域计算全局颜色锚点，绝不分区改脸。
def anchor(frame,face):
    x,y,w,h=face
    def patch(u,v):
        a,b=round((x+u*w)*frame.width),round((y+v*h)*frame.height)
        d=max(1,round(w*frame.width*.048))
        return np.median(np.asarray(frame.crop((a-d,b-d,a+d,b+d))),axis=(0,1))
    vals=np.array([patch(u,v) for u,v in [(.25,.48),(.75,.48),(.5,.02),(.4,.02),(.6,.02),(.32,.56),(.68,.56)]])
    return np.round(np.median(vals,axis=0)*.58+np.mean(vals[:2],axis=0)*.42).astype(int)
def match_tone(frame,face,tone):
    # 只应用 FFmpeg lutrgb。每个颜色通道的值只由同一像素的原值决定。
    if tone=='source':return frame
    base=anchor(frame,face)
    target=np.array([195,149,133])
    if np.any(base<75) or np.any(base>235):raise ValueError('参考区过暗或过亮，请复核原帧和脸框。')
    delta=np.clip((target-base)*.95,-26,48)
    if tone=='match' and np.max(abs(delta))<2:return frame
    shifts=np.clip(delta/np.sin(np.pi*base/255),-32,50)
    if isinstance(tone,tuple):shifts=np.array(tone)
    curve='lutrgb='+':'.join(f'{c}=floor(val+({v:.8f})*sin(PI*val/255)+0.5)' for c,v in zip('rgb',shifts))
    p=subprocess.run(['ffmpeg','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{frame.width}x{frame.height}','-i','pipe:0','-vf',curve,'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],input=frame.tobytes(),stdout=subprocess.PIPE,check=True)
    out=I.frombytes('RGB',frame.size,p.stdout)
    vals=np.arange(256)
    for ch,shift in enumerate(shifts):
        table=np.floor(vals+round(float(shift),8)*np.sin(np.pi*vals/255)+.5).astype(int)
        if np.min(np.diff(table))<0 or not np.array_equal(table[np.asarray(frame.getchannel(ch))],np.asarray(out.getchannel(ch))):
            raise ValueError('未通过全帧逐通道纯调色校验。')
    return out

def portrait(frame,alpha,face,zoom=1.08,tone='match'):
    f=match_tone(frame.convert('RGB'),face,tone)
    m=alpha.convert('L').resize(f.size,L).point(lambda v:(v-51)*1.42).filter(G.GaussianBlur(1.5))
    x,y,w,h=face
    cx=round((x+w/2)*f.width)
    head=m.crop((int(x*f.width),0,int((x+w)*f.width),round((y+h/2)*f.height)))
    bb=head.point(lambda v:255 if v>168 else 0).getbbox()
    if not bb:raise ValueError('无法定位头部，请换一帧。')
    crown=bb[1]
    scale=min(618/(w*f.width),853/((y+h)*f.height-crown))*zoom
    # 只保留与头肩相连的主区域，去掉边缘零散的物体。
    span=round(crown+TEAR/scale)
    empty=np.where(np.max(np.asarray(m)[:span],axis=0)<8)[0]
    left=max((int(i) for i in empty if i<cx),default=0)
    right=min((int(i) for i in empty if i>cx),default=f.width-1)
    if left>0:D.Draw(m).rectangle((0,0,left,f.height),0)
    if right<f.width-1:D.Draw(m).rectangle((right,0,f.width,f.height),0)
    f.putalpha(m)
    f=f.resize((round(f.width*scale),round(f.height*scale)),L)
    px=round(720-(x+w/2)*f.width)
    py=round(66-crown*scale-max(0,zoom-1)*300)
    if py+f.height<TEAR+35:raise ValueError('肩部素材不足，换一帧，保持撕纸线不动。')
    if py+(y+h)*f.height > TEAR-84:raise ValueError('下巴太接近纸边，请换帧。')
    return f,px,py

def paper_edge():
    rng=np.random.default_rng(2)
    return [(x,TEAR+round(22*math.sin(x*.008)+rng.normal(0,5))) for x in range(-4,W+10,5)]

def brush():
    m=I.new('L',(W,125));dr=D.Draw(m)
    for j in range(2):
        pts=[(int(123+i*1194),int(66+29*j-61*i+42*i*i+4*math.sin(i*11))) for i in np.linspace(j*.43,1-.10*j,160)]
        for k in range(159):
            dr.line(pts[k:k+2],255,width=max(2,int((29-12*j)*min(k/12,1,(160-k)/51))))
    _,top,_,bot=m.getbbox()
    return m.crop((0,top,W,bot))

def artwork(person,face,kind):
    if kind not in SYMBOLS:kind=custom_symbol(Path(kind))
    a=I.new('RGB',(W,H),PAPER)
    for x,y,w,t in POSITIONS:
        if kind!='箭头' and x<100 and y>950:continue
        p=motif(kind,w,t,INK)
        a.paste(p,(x-p.width//2,y-p.height//2),p)
    f,px,py=person
    rim=f.getchannel('A')
    # 侧脸贴近镜头左边界时，红色偏移不能穿过透明镜片。
    if face[0]<0:
        D.Draw(rim).rectangle((0,0,round(f.width*(face[0]+face[2]*.42)),round(f.height*(face[1]+face[3]*.56))),0)
    paint(a,rim,RED,px+36,py-6)
    a.paste(f,(px,py),f)
    pts=paper_edge()
    dr=D.Draw(a)
    dr.polygon([(0,H)]+[(x,y-9) for x,y in pts]+[(W,H)],'#D2CEC4')
    dr.polygon([(0,H)]+pts+[(W,H)],PAPER)
    c=motif(kind,405,264,RED,'#161514')
    ax=176 if kind=='箭头' else 56
    ay=TEAR+4-c.height
    shadow=I.new('L',a.size)
    shadow.paste(c.getchannel('A'),(ax+15,ay+14))
    paint(a,shadow.filter(G.GaussianBlur(2)),'#171616')
    a.paste(c,(ax,ay),c)
    protect=I.new("L",a.size)
    protect.paste(f.getchannel("A"),(px,py))
    return a,protect

def finish(a,rows,protect):
    """在无字底板上叠加标题、笔触和纸纹。"""
    for x,y,m in rows:paint(a,m,INK,x,y)
    mark=brush()
    paint(a,mark,RED,0,H-BOTTOM_GAP-mark.height)
    noise=np.random.default_rng(17).normal(0,5.6,(H,W,1)).astype(np.int16)
    noise[:TEAR+36][np.asarray(protect)[:TEAR+36]>0]=0
    return I.fromarray((np.asarray(a).astype(np.int16)+noise).clip(0,255).astype('uint8'))

def save(a,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as dst:
        a.save(dst,format='PNG',icc_profile=(ASSETS/STYLE['icc_file']).read_bytes())

def type_masks(title):
    title=cover_text(title)
    rows=title.splitlines()
    tracking=[{1:.052,2:.067,3:.085}[len(rows)]]*len(rows)
    return [mask(s,k) for s,k in zip(rows,tracking,strict=True)]

def compose(frame,alpha,face,kind,title,zoom=1.08,tone="match"):
    a,protect=artwork(portrait(frame,alpha,face,zoom,tone),face,kind)
    return finish(a,title_layout(title),protect)

SIZES={v['ratio']:tuple(v['size']) for v in STYLE['variants']}
def validate(rows,ratio):
    variant=next(v for v in STYLE['variants'] if v['ratio']==ratio)
    if ratio=='9x16':
        # 按独立全屏版验收，另有专用 3:4，保留左右各 8%。
        variant=dict(variant,title_safe_box_ratio=[.08,.18,.92,1508/1920])
    check_title_boxes([dict(ink_box=[x,y,x+m.width,y+m.height]) for x,y,m in rows],variant)

def texture(a,protect):
    noise=np.random.default_rng(17).normal(0,5.6,(a.height,a.width,1)).astype(np.int16)
    noise[np.asarray(protect)>0]=0
    return I.fromarray((np.asarray(a).astype(np.int16)+noise).clip(0,255).astype('uint8'))

def stamp(a,kind,centers):
    for x,y,w,t in centers:
        p=motif(kind,w,t,INK)
        a.paste(p,(x-p.width//2,y-p.height//2),p)

# 独立全屏构图。撕纸和笔触只随画幅变化。
TALL_TEAR=1104
TALL_MARK=1668

def tall(person,face,kind,title):
    if kind not in SYMBOLS:kind=custom_symbol(Path(kind))
    w,h=SIZES['9x16']
    a=I.new('RGB',(w,h),PAPER)
    guard=I.new('L',a.size)
    stamp(a,kind,[(62,56,202,170),(346,21,145,212),(721,42,188,126),(1028,70,210,103),
                  (104,307,182,210),(932,331,170,87),(12,548,155,243),
                  (1069,546,204,70),(972,787,169,54),(30,756,112,239),(1034,999,190,82)])
    f,px,py=person
    scale=.992 if face[0]>=0 else .92
    if scale!=1:f=f.resize(tuple(round(k*scale) for k in f.size),L)
    x=round(w/2+(px-720)*scale)
    y=round(py*scale)+65
    if y+f.height<TALL_TEAR+34:raise ValueError('全屏构图肩部素材不足，请重新取景。')
    rim=f.getchannel('A')
    if face[0]<0:
        D.Draw(rim).rectangle((0,0,round(f.width*(face[0]+face[2]*.42)),round(f.height*(face[1]+face[3]*.56))),0)
    paint(a,rim,RED,x+31,y-5)
    a.paste(f,(x,y),f)
    guard.paste(f.getchannel('A'),(x,y))
    edge=[(round(u*.75),TALL_TEAR+round((v-TEAR)*.85)) for u,v in paper_edge()]
    dr=D.Draw(a)
    dr.polygon([(0,h)]+[(i,j-8) for i,j in edge]+[(w,h)],'#D2CEC4')
    fill=[(0,h)]+edge+[(w,h)]
    dr.polygon(fill,PAPER)
    D.Draw(guard).polygon(fill,0)
    icon=motif(kind,284 if face[0]>=0 else 250,264,RED,'#161514')
    sx=45 if kind=='箭头' else 32
    sy=TALL_TEAR-icon.height-6
    shadow=I.new('L',a.size)
    shadow.paste(icon.getchannel('A'),(sx+12,sy+10))
    paint(a,shadow.filter(G.GaussianBlur(2)),INK)
    a.paste(icon,(sx,sy),icon)
    masks=type_masks(title)
    rows=fit_block(masks,w//2,(TALL_TEAR+TALL_MARK)//2,896,244,21)
    validate(rows,'9x16')
    for x,y,m in rows:paint(a,m,INK,x,y)
    mark=brush()
    paint(a,mark.resize((1080,54),L),RED,0,TALL_MARK)
    return texture(a,guard)

def fit_block(masks,cx,cy,max_width,max_height,gap):
    for width in range(max_width,0,-2):
        heights=[round(width*m.height/m.width) for m in masks]
        block=sum(heights)+(len(heights)-1)*gap
        if block<=max_height:break
    if min(heights)<50:raise ValueError('字面过小，请在不改变原文的前提下重新断行。')
    y=cy-block//2
    rows=[]
    for m,height in zip(masks,heights,strict=True):
        rows.append((cx-width//2,y,m.resize((width,height),L)))
        y+=height+gap
    return rows

def column_masks(title,override=None):
    import re
    title=cover_text(title)
    if override is not None:
        lines=cover_text(override).splitlines()
        spacing=[.055]*len(lines)
    else:
        lines=title.splitlines()
        spacing=[.055]*len(lines)
    if not 1<=len(lines)<=4 or not all(s.strip() for s in lines):
        raise ValueError('4:3 请使用一至四行非空原文。')
    # 断行只能落在原字符之间或替代原有的词间空格。
    pattern=' ?'.join(re.escape(s) for s in lines)
    if not any(re.fullmatch(pattern,sep.join(title.splitlines())) for sep in ('',' ')):
        raise ValueError('4:3 断行与原文不符，请保持去标点后的原文不变。')
    return [mask(s,t) for s,t in zip(lines,spacing,strict=True)]

def column(a,guard,title,override):
    masks=column_masks(title,override)
    gap={1:0,2:42,3:35,4:28}[len(masks)]
    rows=fit_block(masks,1013,528,616,650,gap)
    validate(rows,'4x3')
    for x,y,m in rows:paint(a,m,INK,x,y)
    x,y,m=rows[-1]
    mark=brush()
    mark=mark.crop(mark.getbbox())
    width=max(m.width,528)
    paint(a,mark.resize((width,round(width*mark.height/mark.width)),L),RED,1013-width//2,y+m.height+50)
    return texture(a,guard)

def wide(person,face,kind,title,ratio,column_title=None):
    w,h=SIZES[ratio]
    cut=810 if w==1920 else 640
    cx=cut//2-8
    a=I.new('RGB',(w,h),PAPER)
    guard=I.new('L',a.size)
    if kind not in SYMBOLS:kind=custom_symbol(Path(kind))
    stamp(a,kind,[(57,90,164,197),(cut-64,52,172,105),(-68 if face[0]<0 else 12,381,148,221),
                  (cut-43,303,151,90),(-66 if face[0]<0 else 64,627,126,266),(cut-48,589,165,78),(cut-37,843,142,104)])
    f,px,py=person
    scale=.80 if w==1920 else .755
    if face[0]<0:
        scale=.805 if w==1920 else .785
        cx-=134
    f=f.resize(tuple(round(k*scale) for k in f.size),L)
    x=cx+round((px-720)*scale)
    y=round(py*scale)+63
    if face[0]<0:y=h-f.height+round(f.height*.018)
    if x>0 and f.getchannel('A').crop((0,0,2,f.height)).getbbox():x=0
    if y+f.height<h:raise ValueError('横版下方肩部素材不足。')
    rim=f.getchannel('A')
    if face[0]<0:
        D.Draw(rim).rectangle((0,0,round(f.width*(face[0]+face[2]*.42)),round(f.height*(face[1]+face[3]*.56))),0)
    paint(a,rim,RED,x+round(36*scale),y-5)
    a.paste(f,(x,y),f)
    guard.paste(f.getchannel('A'),(x,y))
    edge=[(cut+round((v-TEAR)*.77),u) for u,v in paper_edge() if u<h+10]
    dr=D.Draw(a)
    dr.polygon([(w,0)]+[(i-7,j) for i,j in edge]+[(w,h)],'#D2CEC4')
    fill=[(w,0)]+edge+[(w,h)]
    dr.polygon(fill,PAPER)
    D.Draw(guard).polygon(fill,0)
    symbol=motif(kind,round(cut*(.27 if face[0]<0 else .33)),264,RED,'#161514')
    sx=round(cut*.04)
    sy=h-symbol.height-48
    paint(a,symbol.getchannel('A').filter(G.GaussianBlur(1.3)),'#171616',sx+10,sy+10)
    a.paste(symbol,(sx,sy),symbol)
    if ratio=="4x3":return column(a,guard,title,column_title)
    # 右侧排字。以实测字面等宽对齐，每个比例独立缩放。
    left=cut+round(w*.052)
    right=w-math.ceil(.08*w)-3
    masks=type_masks(title)
    gap=30 if w==1920 else 23
    width=right-left
    while width>0:
        heights=[round(width*m.height/m.width) for m in masks]
        block=sum(heights)+(len(heights)-1)*gap
        if block<=500:break
        width-=2
    if width<=0 or min(heights)<40:raise ValueError('横版字面太小，请保留原文重新断行。')
    xx=(left+right-width)//2
    yy=(h-block)//2-32
    rows=[]
    for m,mh in zip(masks,heights):
        rows.append((xx,yy,m.resize((width,mh),L)))
        yy+=mh+gap
    validate(rows,ratio)
    for x,y,m in rows:paint(a,m,INK,x,y)
    mark=brush()
    mark=mark.crop(mark.getbbox())
    paint(a,mark.resize((width,round(width*mark.height/mark.width)),L),RED,xx,yy-gap+round(w*.032))
    return texture(a,guard)

def preview(pics):
    a=I.new('RGB',(2140,1120),'#E7E5DF')
    dr=D.Draw(a)
    for k,x,y,w in [('3x4',40,40,744),('9x16',812,40,558),('16x9',1398,40,704),('4x3',1398,510,704)]:
        pic=pics[k]
        h=round(w*pic.height/pic.width)
        a.paste(pic.resize((w,h),L),(x,y))
        dr.text((x,y+h+10),k.replace('x',':')+'    '+str(pic.width)+' × '+str(pic.height),font=font(26),fill=INK)
    return a

def package(frame,alpha,face,kind,title,out,zoom=1.08,tone='match',proof=None,column_title=None):
    title=cover_text(title)
    rows=title_layout(title)
    person=portrait(frame,alpha,face,zoom,tone)
    art,protect=artwork(person,face,kind)
    pics={'9x16':tall(person,face,kind,title),'3x4':finish(art,rows,protect)}
    for k in ('16x9','4x3'):pics[k]=wide(person,face,kind,title,k,column_title)
    if proof is not None:
        with I.open(proof) as ref:
            if not np.array_equal(np.asarray(ref),np.asarray(pics['3x4'])):
                raise ValueError('3:4 与现行成品不一致，请先核对原帧和规则。')
    if out.exists():raise ValueError('请使用新的交付目录。')
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/out.name
        for k,pic in pics.items():
            dest=stage/('封面-'+k+'.png')
            if k=='3x4' and proof is not None:
                import shutil
                stage.mkdir(exist_ok=True)
                shutil.copyfile(proof,dest)
            else:save(pic,dest)
            with I.open(dest) as check:
                if check.size!=SIZES[k] or not check.info.get('icc_profile'):raise ValueError('尺寸或色彩配置错误')
                check.verify()
        preview(pics).save(stage/'总预览图.jpg',quality=95,subsampling=0,icc_profile=(ASSETS/STYLE['icc_file']).read_bytes())
        stage.rename(out)

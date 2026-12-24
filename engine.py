from functools import lru_cache
from pathlib import Path
import math
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
import imageio_ffmpeg as ff

ASSETS = Path(__file__).parent / "assets"
RAMPS = [" .:-=+*({#%@", " .'~:/!+<>xX$#@", " .:01", " .░▒▓█"]
BG = (7, 8, 10)
COLORS = [None, (240,245,249), (192,255,86), (166,145,255), (255,132,72)]
FPS = 30


@lru_cache(maxsize=32)
def atlas(ramp, w, h):
    font = ImageFont.truetype(str(ASSETS/'mono.ttf'), int(min(w*1.72,h*1.25)))
    masks = []
    for c in ramp:
        tile = Image.new("L",(w,h))
        ImageDraw.Draw(tile).text((w/2,h/2),c,255,font=font,anchor='mm')
        masks.append(np.asarray(tile))
    return np.stack(masks)


def render(image, t, settings, as_text=False):
    cols, contrast, light, palette, ramp, invert, motion, glow = settings
    rows = max(1,round(cols*image.height/image.width*.72))
    rgb = np.asarray(image.resize((cols,rows),Image.Resampling.BOX),np.float32)
    rgb = (rgb-90)*(contrast/100)+90+light
    if invert:
        rgb = 255-rgb
    if motion:
        y,x = np.ogrid[:rows,:cols]
        phase = 2*np.pi*t/3
        if motion == 1:
            rgb *= (1+.34*np.sin(x*.085+y*.055-phase))[...,None]
        elif motion == 2:
            rgb = rgb[np.arange(rows)[:,None],(x+np.rint(3*np.sin(y*.15+phase)).astype(int))%cols]
        else:
            rgb *= (0.92+.42*math.sin(phase))
    rgb = rgb.clip(0,255)
    lum = rgb @ np.array([.27,.56,.17],np.float32)
    indices = np.minimum((lum*(len(ramp)/255)).astype(int),len(ramp)-1)
    if as_text:
        return '\n'.join(''.join(row) for row in np.array(list(ramp))[indices])
    if palette:
        rgb = np.asarray(COLORS[palette],np.float32)*(0.35+lum[...,None]/350)
    w = max(4,round(1440/cols))
    h = max(5,round(w/.72))
    mask = atlas(ramp,w,h)[indices].transpose(0,2,1,3)
    # Multiply the glyph alpha by the cell color without per-character draw calls.
    size = (cols*w,rows*h)
    ink = Image.fromarray((rgb*(1+glow/100)).clip(0,255).astype('uint8')).resize(size,Image.Resampling.NEAREST)
    return Image.composite(ink, Image.new('RGB',size,BG),Image.fromarray(mask.reshape(size[::-1])))

@lru_cache(maxsize=1)
def knot():
    u,v = np.mgrid[0:2*np.pi:620j,0:2*np.pi:120j]
    center = np.stack([(2+np.cos(3*u))*np.cos(2*u),(2+np.cos(3*u))*np.sin(2*u),np.sin(3*u)],-1)
    def unit(a):
        return a/np.linalg.norm(a,axis=-1,keepdims=True)
    tangent = unit(np.gradient(center,axis=0))
    n = unit(np.cross(tangent,[0,0,1]))
    normal = n*np.cos(v[...,None])+np.cross(tangent,n)*np.sin(v[...,None])
    return tuple(a.reshape(-1,3).astype('f') for a in (center+.79*normal,normal))


def demo(t):
    p,n = knot()
    a = t*np.pi/6
    c,s = math.cos(a),math.sin(a)
    rot = np.array([[c,s,0],[-s,c,0],[0,0,1]],'f') @ np.array([[1,0,0],[0,.91,.415],[0,-.415,.91]],'f')
    x,y,z = (p@rot).T
    nx,ny,nz = (n@rot).T
    idx = (190+y*46).astype(int)*440+(220+x*46).astype(int)
    depth = np.full(440*380,-9,'f')
    np.maximum.at(depth,idx,z)
    visible = (z==depth[idx]) & (nz>0)
    k = np.clip(.45-.39*nx-.5*ny+.24*nz+.11*z,.11,1)
    color = np.stack([140+95*k,102+143*k,255+0*k],1)*k[:,None]
    canvas = np.zeros((380*440,3),'uint8')
    for offset in (0,1,440,441):
        canvas[idx[visible]+offset]=color[visible]
    return Image.fromarray(canvas.reshape(380,440,3))





class Source:
    def __init__(self,path=None):
        self.path = path
        self.video = self.pic = None
        self.duration = 12
        self.size = (440,380)
        if path is None:
            return
        try:
            self.pic = Image.open(path)
        except UnidentifiedImageError:
            self.start_video(0)
            self.duration = self.meta['duration']
            self.size = self.meta['size']
            if not 0 < self.duration < 86400:
                raise ValueError("Не удалось определить длительность")
        else:
            self.size = self.pic.size
            self.times = []
            if getattr(self.pic,'is_animated',False):
                total = 0
                for i in range(self.pic.n_frames):
                    self.pic.seek(i)
                    total += max(10,self.pic.info.get('duration',100))
                    self.times.append(total)
                self.duration = total/1000
                self.pic.seek(0)
            else:
                self.duration = 3
                self.pic = ImageOps.exif_transpose(self.pic)
                self.size = self.pic.size
        if not .2 <= self.size[0]/self.size[1] <= 8:
            raise ValueError("Поддерживаются пропорции от 1:5 до 8:1")

    def start_video(self,t):
        self.close()
        self.video = ff.read_frames(str(self.path),input_params=['-protocol_whitelist','file,pipe','-ss',str(t)],
                                    output_params=['-vf',f'scale=640:-1,fps={FPS}'])
        self.meta = next(self.video)
        self.index = round(t*FPS)-1

    def frame(self,t):
        if self.path is None:
            return demo(t)
        if self.pic is not None:
            if self.times:
                import bisect
                self.pic.seek(min(len(self.times)-1,bisect.bisect_right(self.times,t*1000)))
            if 'A' in self.pic.getbands() or 'transparency' in self.pic.info:
                layer = self.pic.convert('RGBA')
                out = Image.new('RGB',layer.size)
                out.paste(layer,mask=layer.getchannel('A'))
                return out
            return self.pic.convert('RGB')
        i = round(t*FPS)
        if i < self.index or i-self.index>12:
            self.start_video(i/FPS)
        while self.index<i:
            data = next(self.video,None)
            if data is None:
                if hasattr(self,'last'):
                    break
                raise ValueError("Нет кадров")
            self.last = Image.frombytes('RGB',self.meta['size'],data)
            self.index += 1
        return self.last

    def close(self):
        if self.video:
            self.video.close()
        if self.pic:
            self.pic.close()




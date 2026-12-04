from PIL import Image, ImageDraw, ImageFont
import math, os, wave, struct, subprocess
import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np

W, H, FPS, SECONDS = 720, 1280, 15, 45
OUT = "output/zavi_episode_01.mp4"
os.makedirs("output", exist_ok=True)

def font(n, bold=False):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try: return ImageFont.truetype(p, n)
    except OSError: return ImageFont.load_default()

def label(d, y, s, size=34, color="white"):
    f=font(size, True); b=d.textbbox((0,0),s,font=f,stroke_width=2)
    d.text(((W-(b[2]-b[0]))//2,y),s,font=f,fill=color,stroke_width=2,stroke_fill="#24304a")

def zavi(d,x,y,t,scale=1,celebrate=False):
    s=scale
    # ground shadow
    d.ellipse((x-58*s,y+300*s,x+58*s,y+318*s),fill="#54715a")
    # jeans and shoes
    d.rectangle((x-39*s,y+205*s,x-5*s,y+292*s),fill="#24558e")
    d.rectangle((x+5*s,y+205*s,x+39*s,y+292*s),fill="#24558e")
    d.line((x-23*s,y+285*s,x-30*s,y+312*s),fill="#171c28",width=max(3,int(13*s)))
    d.line((x+23*s,y+285*s,x+30*s,y+312*s),fill="#171c28",width=max(3,int(13*s)))
    d.line((x-48*s,y+313*s,x-8*s,y+313*s),fill="white",width=max(3,int(9*s)))
    d.line((x+8*s,y+313*s,x+48*s,y+313*s),fill="white",width=max(3,int(9*s)))
    # white shirt, arms
    d.rounded_rectangle((x-57*s,y+90*s,x+57*s,y+224*s),radius=int(15*s),fill="#f8f8f2",outline="#cbd1da",width=2)
    arm_y=y+112*s
    if celebrate:
        d.line((x-45*s,arm_y,x-82*s,y+35*s),fill="#c58c68",width=max(4,int(17*s)))
        d.line((x+45*s,arm_y,x+82*s,y+35*s),fill="#c58c68",width=max(4,int(17*s)))
    else:
        d.line((x-45*s,arm_y,x-76*s,y+205*s),fill="#c58c68",width=max(4,int(17*s)))
        d.line((x+45*s,arm_y,x+76*s,y+205*s),fill="#c58c68",width=max(4,int(17*s)))
    # neck and face
    d.rectangle((x-12*s,y+73*s,x+12*s,y+105*s),fill="#c58c68")
    d.ellipse((x-51*s,y-18*s,x+51*s,y+100*s),fill="#d5a078",outline="#8d5d47",width=2)
    # short black hair
    d.pieslice((x-53*s,y-28*s,x+53*s,y+62*s),180,360,fill="#292321")
    for ox in [-36,-18,0,18,36]:
        d.ellipse((x+(ox-12)*s,y-27*s,x+(ox+12)*s,y+20*s),fill="#292321")
    d.ellipse((x-25*s,y+37*s,x-15*s,y+49*s),fill="#252525")
    d.ellipse((x+15*s,y+37*s,x+25*s,y+49*s),fill="#252525")
    d.arc((x-14*s,y+49*s,x+14*s,y+67*s),5,175,fill="#74473a",width=max(1,int(2*s)))

def frame(t):
    im=Image.new("RGB",(W,H),"#83c6f4"); d=ImageDraw.Draw(im)
    # clouds
    for x,y in [(100,175),(520,210),(350,110)]:
        d.ellipse((x-60,y-20,x+60,y+35),fill="white")
        d.ellipse((x-30,y-48,x+35,y+35),fill="white")
    # stylized block-game landscape
    d.rectangle((0,820,W,H),fill="#62b66a")
    for x,h in [(25,240),(535,310),(630,190)]:
        d.rectangle((x,820-h,x+105,820),fill="#829bc5")
        for wy in range(820-h+35,790,75):
            d.rectangle((x+20,wy,x+42,wy+26),fill="#ffe39a")
    for x in range(-20,800,170):
        d.rectangle((x,810,x+125,860),fill="#9b7654")
        d.rectangle((x,800,x+125,820),fill="#398b50")
    if t < 6:
        label(d,75,"PETUALANGAN ZAVI",48)
        label(d,145,"Dari pemula menjadi juara!",26)
        zavi(d,360,475,t)
    elif t < 15:
        label(d,75,"LEVEL 1: BELAJAR",42)
        label(d,140,"Zavi mencoba mengendalikan game",24)
        zavi(d,360,475,t)
        d.rounded_rectangle((265,865,455,950),radius=25,fill="#30394d")
        d.ellipse((292,890,330,928),fill="#f4f4f4")
        d.rectangle((385,900,425,912),fill="#f4f4f4")
        label(d,1030,"Ups! Salah tombol lagi!",32)
    elif t < 24:
        label(d,75,"JANGAN MENYERAH!",46)
        label(d,140,"Latihan, coba lagi, dan fokus",26)
        for i in range(4):
            x=70+i*155
            d.rectangle((x,760-(i%2)*70,x+90,850),fill="#e8b64d")
        zavi(d,120+(t-15)*48,450+abs(math.sin(t*4))*20,t,0.9)
        label(d,1040,"Sedikit demi sedikit, Zavi makin hebat",24)
    elif t < 35:
        label(d,75,"TANTANGAN TERAKHIR",42)
        label(d,140,"Satu lompatan menuju garis akhir!",24)
        d.rectangle((535,570,655,820),fill="#edbd43")
        d.rectangle((560,510,630,570),fill="#ffe49a")
        zavi(d,220+(t-24)*25,420+abs(math.sin(t*3))*-50,t,0.95)
        label(d,1050,"Ayo, Zavi! Kamu pasti bisa!",30)
    else:
        label(d,70,"ZAVI JUARA!",58,"#ffdf62")
        label(d,150,"Kerja keras tidak pernah sia-sia",26)
        d.rounded_rectangle((300,420,420,555),radius=18,fill="#ffcf35",outline="#a87512",width=6)
        d.arc((250,420,340,550),70,290,fill="#ffcf35",width=18)
        d.arc((380,420,470,550),250,110,fill="#ffcf35",width=18)
        d.rectangle((345,555,375,615),fill="#ffcf35")
        d.rectangle((315,615,405,640),fill="#a87512")
        zavi(d,360,650,t,0.85,True)
        for i in range(24):
            x=(i*97+int(t*30))%W; y=(i*173+int(t*52))%760
            d.rectangle((x,y,x+9,y+17),fill=["#ff6464","#ffe052","#53d8ae"][i%3])
        label(d,1090,"BERANI MENCOBA, BERANI BERHASIL!",23)
    return np.asarray(im)

def make_music(path):
    rate=44100
    notes=[261.63,329.63,392.0,523.25,392.0,329.63]
    with wave.open(path,"w") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        for n in range(rate*SECONDS):
            t=n/rate; f=notes[int(t*2)%len(notes)]
            env=min(1,t*2,max(0,(SECONDS-t)*2))
            v=int(1500*env*(math.sin(2*math.pi*f*t)+0.25*math.sin(4*math.pi*f*t)))
            w.writeframesraw(struct.pack("<hh",v,v))

def main():
    silent="output/silent.mp4"; audio="output/music.wav"
    with imageio.get_writer(silent,fps=FPS,codec="libx264",quality=8,macro_block_size=16) as wr:
        for i in range(FPS*SECONDS): wr.append_data(frame(i/FPS))
    make_music(audio)
    ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ffmpeg,"-y","-i",silent,"-i",audio,"-c:v","copy","-c:a","aac","-shortest",OUT],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    os.remove(silent); os.remove(audio)
    print("Selesai:",OUT)

if __name__=="__main__": main()

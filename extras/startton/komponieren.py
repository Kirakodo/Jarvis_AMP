"""Die 10 Startmelodien (server/hud/assets/startton) neu erzeugen. Eigene Kompositionen, Klänge aus FluidR3 GM (Frank Wen, MIT-Lizenz).

Braucht: apt install fluidsynth fluid-soundfont-gm ffmpeg, pip install numpy scipy mido. Aufruf im leeren Ordner: mkdir bau && python komponieren.py
Ergebnis: bau/melodie-N.m4a (PC) und bau/melodie-N-handy.m4a (Handy).
"""
import numpy as np,mido,subprocess as sp,sys
from concurrent.futures import ThreadPoolExecutor
from scipy.signal import lfilter,butter,sosfilt,resample_poly,fftconvolve,iirpeak
from scipy.io import wavfile
SR=44100;SF='/usr/share/sounds/sf2/FluidR3_GM.sf2'
flt=lambda x,f,t,o=2:sosfilt(butter(o,f,t,fs=SR,output='sos'),x,axis=0)
P=lambda r:[r,r+7,r+12]
# (Schlag, Dauer, Noten, Anschlag); Schlagzeug: (Schlag, Taste, Anschlag)
def ch(*l):return [(t,d,P(r),v) for t,d,r,v in l]
def mel(*l):return [(t,d,[n],v) for t,d,n,v in l]
def arp(t0,s,ns,d,v=88):return [(t0+i*s,d,[n],v+(6 if i%4==0 else 0)) for i,n in enumerate(ns)]
def beat(a,b,k,s,h,hs=.5):
    e=[(a+x,36,115) for x in k]+[(a+x,38,112) for x in s];x=a
    if h: 
        while x<b-.01:e.append((x,h,78 if (x-a)%1 else 95));x+=hs
    return e
S={}
S[1]=dict(n='Heldenriff',bpm=126,end=8,tk=4,rg=ch((0,.9,40,118),(1.5,.45,43,112),(2,.9,45,116),(3.5,.45,47,112),(4,.9,50,116),(5,.45,47,110),(5.5,.45,50,112),(6,.45,45,112),(6.5,.45,47,112),(7,.9,50,116),(8,5,40,124)),
  mu=mel(*[(x,.2,40,105) for x in(1,1.25,3,3.25)]),ld=mel((4,.9,74,112),(5,.45,71,108),(5.5,.45,74,110),(6,.45,76,112),(6.5,.45,78,112),(7,.9,81,116),(8,5,83,120)),
  ba=mel((0,1.4,28,115),(1.5,.45,31,110),(2,1.4,33,112),(3.5,.45,35,110),(4,.9,38,112),(5,.45,35,110),(5.5,.45,38,110),(6,.45,33,110),(6.5,.45,35,110),(7,.9,38,112),(8,5,28,120)),dr=beat(0,7,(0,1.5,2,3.5,4,5.5,6),(1,3,5),42)+[(0,49,115),(4,49,108),(7,38,110),(7.25,38,115),(7.5,45,118),(7.75,45,120),(8,49,125),(8,36,125)])
S[2]=dict(n='Zündung',bpm=150,end=10,tk=6,mu=mel(*[(i*.5,.4,38,88+i*2) for i in range(16) if i not in(3,7,11)]),rg=ch((1.5,.45,41,112),(3.5,.45,43,114),(5.5,.45,46,116),(8,.45,48,118),(8.75,.45,48,118),(9.25,.6,49-1,120),(10,6,38,126)),
  ld=mel((6,.5,62,104),(6.5,.5,65,106),(7,.5,69,110),(7.5,.5,72,112),(8,1.9,74,116),(10,6,77,122)),ba=mel(*[(i*.5,.45,26+12,100) for i in range(16)],(8,.45,36,115),(8.75,.45,36,115),(9.25,.6,36,118),(10,6,26+12,122)),
  dr=[(i,36,110) for i in range(8)]+[(i*.5,42,80) for i in range(16)]+[(x,38,100+x) for x in(6,6.5,7,7.25,7.5,7.75)]+[(8,36,120),(8,49,115),(8.75,36,120),(8.75,38,115),(9.25,36,120),(9.25,38,118),(10,36,126),(10,49,126),(10,57,120)])
S[3]=dict(n='Hymne',bpm=112,end=7,tk=4,rg=ch((0,1.9,45,112),(2,1.9,41,112),(4,1.4,48,114),(5.5,1.4,43,116),(7,5,45,122)),ld=mel((0,1.4,69,112),(1.5,.45,71,108),(2,.95,72,112),(3,.95,76,114),(4,1.4,79,116),(5.5,.45,76,110),(6,.45,74,110),(6.5,.45,76,112),(7,5,81,122)),
  l2=mel((0,1.4,64,104),(1.5,.45,67,100),(2,.95,69,104),(3,.95,72,106),(4,1.4,76,108),(5.5,.45,72,102),(6,.45,71,102),(6.5,.45,72,104),(7,5,76,114)),ba=mel((0,1.9,33,112),(2,1.9,29,112),(4,1.4,36,112),(5.5,1.4,31,112),(7,5,33,120)),dr=beat(0,6.5,(0,2,2.5,4,5.5),(1,3,5),51)+[(0,49,118),(4,49,110),(6,38,112),(6.25,50,114),(6.5,47,116),(6.75,45,120),(7,36,125),(7,49,126)])
sw=2/3
S[4]=dict(n='Blues-Rock',bpm=116,end=8,tk=4,rg=[(0,.6,[45,52],115),(sw,.3,[45,52],100),(1,.6,[45,54],112),(1+sw,.3,[45,54],100),(2,.6,[45,55],114),(2+sw,.3,[45,54],100),(3,.5,[45,52],110),(4,.6,[50,57],114),(4+sw,.3,[50,59],102),(5,.6,[50,60],114),(6,.5,[52,56,59,62],118),(6+sw,.3,[52,56,59,62],108),(8,5,[45,52,57,61,64],124)],
  ld=mel((3+sw,.3,69,108),(4,.6,72,112),(4+sw,.3,74,108),(5,.3,75,112),(5+1/3,.3,74,106),(5+sw,.3,72,108),(6,.6,76,114),(6+sw,.3,79,110),(7,.3,76,112),(7+1/3,.3,74,108),(7+sw,.3,72,110),(8,5,69,120)),
  ba=mel((0,.9,33,112),(1,.9,37,106),(2,.9,40,108),(3,.9,42,106),(4,.9,38,110),(5,.9,42,106),(6,.9,40,112),(7,.3,40,108),(7+sw,.3,44,108),(8,5,33,118)),dr=[(i,51,95) for i in range(8)]+[(i+sw,51,72) for i in range(8)]+[(i,36,112) for i in(0,2,4,6)]+[(i,38,112) for i in(1,3,5,7)]+[(7+1/3,38,108),(7+sw,38,115),(8,36,124),(8,49,124),(0,49,108)])
S[5]=dict(n='Cyber',bpm=128,end=8,tk=4,cl=arp(0,.25,[52,59,64,67,71,67,64,59]*2+[48,55,60,64,67,64,60,55]+[50,57,62,66,69,66,62,57],.6),rg=ch((4,1.9,48,108),(6,1.9,50,112),(8,5,52-12,122)),ld=mel((4,.95,79,108),(5,.95,76,108),(6,.95,78,110),(7,.95,81,114),(8,5,83,118)),
  sy=mel(*[(i*.5,.4,28 if i<8 else 24 if i<12 else 26,105) for i in range(16)],(8,5,28,118)),dr=[(i,36,120) for i in range(8)]+[(i+.5,46,80) for i in range(8)]+[(i,39,95) for i in(1,3,5,7)]+[(7.5,38,110),(7.75,38,116),(8,36,125),(8,49,120)])
S[6]=dict(n='Wüste',bpm=120,end=7.5,tk=4,tw=mel((0,.5,52,115),(.5,.5,55,110),(1,1.4,57,116),(2.5,.45,59,110),(3,.95,55,112),(4,.5,52,114),(4.5,.5,55,110),(5,.95,59,116),(6,.5,62,114),(6.5,.95,59,112),(7.5,5,52,122)),cl=[(1,1.4,[57,60,64],80),(3,.9,[55,59,64],80),(5,.9,[52,59,64,67],84),(6.5,.9,[47,59,63,66],88),(7.5,5,[40,52,59,64,67,76],104)],
  ba=mel((0,.95,28,110),(1,1.4,33,110),(2.5,.45,35,100),(3,.95,31,108),(4,.95,28,110),(5,.95,31,108),(6,.45,26,108),(6.5,.95,35,110),(7.5,5,28,118)),dr=[(x,36,108) for x in(0,1.5,2,3.5,4,5.5,6)]+[(x,38,95) for x in(1,3,5)]+[(i*.5,70,70) for i in range(14)]+[(6.5,45,112),(6.75,45,108),(7,43,115),(7.25,43,118),(7.5,36,122),(7.5,49,118)])
S[7]=dict(n='Kino-Epos',bpm=100,end=6,tk=3,rg=ch((0,1.9,38,108),(2,.95,46,110),(3,.95,41,112),(4,.95,48,114),(5,.95,45,116),(6,5,38,126)),ld=mel((2,.95,74,106),(3,.95,77,110),(4,.6,79,112),(4.66,.3,77,108),(5,.95,76,114),(6,5,81,120)),st=[(0,1.95,[50,57,62,65],96),(2,.98,[46,58,62,65],100),(3,.98,[53,57,60,65],104),(4,.98,[48,60,64,67],108),(5,.98,[45,57,61,64],112),(6,5,[38,50,57,62,65,69],122)],
  co=[(4,1.95,[60,64,67],100),(6,5,[62,65,69,74],116)],ba=mel((0,1.9,26+12,112),(2,.9,34,112),(3,.9,29,112),(4,.9,36,112),(5,.9,33,114),(6,5,26+12,122)),dr=[(0,41,120),(0,36,120),(1,41,100),(1.5,43,104),(2,36,118),(2,41,115),(3,36,118),(3,41,112),(4,36,118),(4,41,116),(4.5,43,110),(5,45,114),(5.25,45,116),(5.5,47,118),(5.75,48,121),(6,36,127),(6,41,126),(6,49,127),(6,57,122)])
S[8]=dict(n='Funk',bpm=108,end=7,tk=3,cl=[(t,.14 if d else .3,n,v) for t,d,n,v in[(0,0,[52,59,62,67],112),(.75,1,[52,59,62,67],90),(1.25,1,[52,59,62,67],96),(1.5,1,[54,61,64,69],108),(1.75,1,[52,59,62,67],96),(2.5,1,[52,59,62,67],98),(2.75,1,[52,59,62,67],90),(3,0,[57,61,64,67],112),(3.75,1,[57,61,64,67],94),(4.25,1,[57,61,64,67],96),(4.5,1,[57,62,66,69],108),(5,0,[59,63,66,69],112),(5.5,1,[59,63,66,69],104),(5.75,1,[59,63,66,69],100)]]+[(7,5,[52,59,62,67,71],112)],
  ld=mel((5.5,.2,71,106),(5.75,.2,74,106),(6,.45,76,112),(6.5,.2,79,110),(6.75,.2,78,108),(7,5,76,116)),ba=mel((0,.4,28,120),(.5,.2,40,110),(.75,.2,38,100),(1.5,.3,31,112),(2,.4,28,114),(2.5,.2,35,106),(2.75,.2,38,106),(3,.4,33,118),(3.5,.2,45,108),(4.25,.2,43,104),(4.5,.3,36,112),(5,.4,35,118),(5.5,.2,35,110),(6,.4,35,110),(6.5,.4,39,112),(7,5,28,120)),
  dr=[(i*.25,42,92 if i%4==0 else 66) for i in range(26)]+[(x,36,115) for x in(0,.75,2.5,3,3.75,5,5.5)]+[(x,38,114) for x in(1,3+.99,6)]+[(1.75,38,55),(2.25,38,55),(6.5,38,112),(6.75,38,117),(7,36,124),(7,49,120)])
S[9]=dict(n='Metal-Galopp',bpm=160,end=10,tk=6,mu=mel(*[(b+o,.2,40,v) for b in(0,1,2,4,5,6) for o,v in((0,116),(.5,100),(.75,100))]),rg=ch((3,.45,43,118),(3.5,.45,42,116),(7,.45,46,118),(7.5,.45,45,116),(8,.45,43,118),(8.5,.45,45,118),(9,.9,47,120),(10,6,40,126)),
  ld=mel(*[(6+i*.25,.24,n,106+i%4) for i,n in enumerate([64,67,71,67,66,69,73,69,67,71,74,71,71,74,78,74])],(10,6,76,122)),ba=mel(*[(b+o,.22,28,110) for b in(0,1,2,4,5,6) for o in(0,.5,.75)],(3,.45,31,114),(3.5,.45,30,114),(7,.45,34,114),(7.5,.45,33,114),(8,.45,31,114),(8.5,.45,33,114),(9,.9,35,116),(10,6,28,120)),
  dr=[(b+o,36,112) for b in range(8) for o in(0,.5,.75)]+[(b,38,116) for b in(1,3,5,7)]+[(b,51,95) for b in range(8)]+[(0,49,118),(4,49,112),(8,36,120),(8,49,118),(8.5,38,116),(9,36,118)]+[(9+i*.25,45-i%2*2,112+3*i) for i in range(4)]+[(10,36,127),(10,49,127),(10,57,122)])
S[10]=dict(n='Ruhig und klar',bpm=92,end=5.5,tk=3,cl=arp(0,.5,[50,57,62,66,69,74],3.2,92)+arp(3,.5,[43,55,59,62,67],2.6,94)+[(5.5,5,[50,57,62,66,69,76],104)],ld=mel((1.5,.95,78,78),(2.5,.48,76,76),(3,1.4,74,82),(4.5,.48,76,80),(5,.48,79,84),(5.5,5,78,92)),st=[(0,3,[50,57,66],62),(3,2.5,[43,55,62],70),(5.5,5,[38,50,57,62,66],84)],ba=mel((0,2.9,38,92),(3,2.4,31,94),(5.5,5,26+12,104)),dr=[(5.5,49,72),(5.5,36,96)])
PR=dict(rg=27,r2=27,mu=28,m2=28,cl=27,tw=26,ld=29,l2=29,ba=34,sy=38,st=48,co=52)
def stem(k,part,ev,bpm,L,off,seed):
    if not ev:return None
    r=np.random.default_rng(seed);T=2400;q=60/bpm;ms=[]
    tk=lambda s:int(round(s*T*2))      # 120 bpm: 2 Schlaege je Sekunde
    c=9 if part=='dr' else 0
    if part!='dr':ms.append((0,0,mido.Message('program_change',program=PR[part],channel=c)))
    for e in ev:
        if part=='dr':t,n,v=e;d=.3;ns=[n]
        else:t,d,ns,v=e
        if t<off-.01:
            if part in('dr','ld','l2') or t+d<off+.15:continue
            d-=off-t;t=off
        t=(t-off)*q
        t=max(0,t)+.02+(0 if part=='dr' else abs(r.normal(0,.003)));st=.005 if part in('rg','r2') else .011 if part=='cl' and len(ns)>2 else 0
        for i,n in enumerate(ns):
            ms.append((tk(t+i*st),2,mido.Message('note_on',note=n,velocity=int(np.clip(v+r.normal(0,2),1,127)),channel=c)));ms.append((tk(t+max(.05,d*q)),1,mido.Message('note_off',note=n,channel=c)))
        if part in('ld','l2') and d*q>.45:        # Vibrato auf langen Toenen
            for x in np.arange(.22,min(d*q,3)-.05,.012):ms.append((tk(t+x),3,mido.Message('pitchwheel',pitch=int(900*min(1,(x-.22)*3)*np.sin(2*np.pi*5.4*x)),channel=c)))
            ms.append((tk(t+d*q),0,mido.Message('pitchwheel',pitch=0,channel=c)))
    ms.sort(key=lambda m:(m[0],m[1]));mf=mido.MidiFile(ticks_per_beat=T);tr=mido.MidiTrack();mf.tracks.append(tr);p=0
    for a,_,m in ms:tr.append(m.copy(time=a-p));p=a
    tr.append(mido.MetaMessage('end_of_track',time=tk(1)));f=f'bau/{k}_{part}';mf.save(f+'.mid')
    sp.run(['fluidsynth','-ni','-q','-R','0','-C','0','-g','0.7','-r',str(SR),'-F',f+'.wav',SF,f+'.mid'],check=True,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    x=wavfile.read(f+'.wav')[1]/32768.;n=int(L*SR);y=np.zeros((n,2));y[:min(n,len(x))]=x[:n];return y
def amp(x,g,lo=4500):
    x=x.mean(1);x=x/(np.abs(x).max()+1e-9);x=flt(x,110,'high');b,a=iirpeak(800,.7,fs=SR);x=x+.6*lfilter(b,a,x)
    u=resample_poly(x,4,1)*g;u=np.tanh(u+.15)-np.tanh(.15);u=np.tanh(1.5*u);x=resample_poly(u,1,4)[:len(x)]
    x=flt(flt(x,80,'high'),lo,'low',4);b,a=iirpeak(2600,1,fs=SR);x=x+.6*lfilter(b,a,x);b,a=iirpeak(120,1,fs=SR);return x+.4*lfilter(b,a,x)
rms=lambda x:np.sqrt((x**2)[np.abs(x)>1e-4].mean()) if (np.abs(x)>1e-4).any() else 1
nz=lambda x,v:x/rms(x)*v
def pan(m,p):return np.stack([m*np.cos((p+1)*np.pi/4),m*np.sin((p+1)*np.pi/4)],1)*1.2
def hall(x,w,d,s=1):
    r=np.random.default_rng(s);n=int(d*SR);t=np.arange(n)/n;o=x.copy()
    for k in(0,1):
        h=flt(flt(r.normal(size=n)*np.exp(-6*t),5500,'low'),250,'high');h[:int(.015*SR)]=0;h/=np.sqrt((h**2).sum());o[:,k]+=w*fftconvolve(x[:,k],h)[:len(x)]
    return o
def echo(x,t,g):
    y=x.copy()
    for i in(1,2,3):
        d=int(i*t*SR);z=np.zeros_like(x);z[d:]=x[:-d]*g**i;y+=z[:,::-1] if i%2 else z
    return y
def bau(k,kurz):
    s=S[k];q=60/s['bpm'];off={1:6.5,2:8.75,3:6,4:7,5:7,6:6,7:5,8:6,9:8.5,10:4.5}[k] if kurz else 0;L=(s['end']-off)*q+(.95 if kurz else 2.3);mix=np.zeros((int(L*SR),2))
    g=lambda p,sd=0,src=None:stem(f"{k}{'k' if kurz else 'l'}",p,s.get(src or p),s['bpm'],L,off,k*10+sd)
    hart={2:26,9:30,4:7,3:14,7:18}.get(k,13)
    for p,p2,v in(('rg','r2',.115),('mu','m2',.095)):
        for a,(n,sd,pn) in enumerate(((p,1,-.85),(p2,2,.85))):
            x=g(n,sd,p)
            if x is not None:mix+=pan(nz(amp(x,hart*(1 if a==0 else .85),4600-300*a),v),pn)
    for p,pn,v in(('ld',.12,.10),('l2',-.35,.075)):
        x=g(p,3)
        if x is not None:
            y=nz(amp(x,2.2 if k in(8,10) else 5,5200),v*(.55 if k==10 else 1));mix+=hall(echo(pan(y,pn),q*.75,.3),.3,1.6)
    x=g('cl',4)
    if x is not None:
        x=flt(x,120,'high');m=x.mean(1);t=np.arange(len(m));w=np.interp(t-(.012+.003*np.sin(2*np.pi*.8*t/SR))*SR,t,m);y=np.stack([m+.6*w,m-.6*w],1)
        y=np.tanh(y/np.abs(y).max()*1.6);y=nz(y,.15 if k in(5,8,10) else .07);mix+=hall(echo(y,q*.75,.38) if k in(5,10) else y,.25,1.8)
    x=g('tw',5)
    if x is not None:
        m=np.tanh(x.mean(1)/np.abs(x).max()*2.2);t=np.arange(len(m))/SR;m*=1-.32*(1+np.sin(2*np.pi*6.2*t))/2;mix+=hall(pan(nz(m,.16),0),.5,2)
    for p,v in(('ba',.115),('sy',.12),('st',.10 if k==7 else .05),('co',.07)):
        x=g(p,6)
        if x is not None:
            if p in('ba','sy'):x=np.repeat(np.tanh(2*flt(x.mean(1),35,'high')/np.abs(x).max())[:,None],2,1)
            y=nz(x,v);mix+=hall(y,.35,2) if p in('st','co') else y
    x=g('dr',7)
    if x is not None:mix+=hall(x/np.abs(x).max()*(.62 if k!=10 else .2),.16,1.2)
    mix=flt(mix,32,'high');r=int((.7 if kurz else 1.3)*SR);mix[-r:]*=(np.cos(np.linspace(0,np.pi/2,r))**2)[:,None]
    f=f"bau/melodie-{k}{'-handy' if kurz else ''}";wavfile.write(f+'.raw.wav',SR,mix.astype(np.float32))
    sp.run(['ffmpeg','-v','error','-y','-i',f+'.raw.wav','-af','acompressor=threshold=-16dB:ratio=2.2:attack=12:release=140:makeup=1.5,volume=0dB,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100','-c:a','aac','-b:a','128k','-map_metadata','-1',f+'.m4a'],check=True)
    e=sp.run(['ffmpeg','-hide_banner','-i',f+'.m4a','-af','ebur128=peak=true','-f','null','-'],capture_output=True,text=True).stderr.split('Summary')[-1].split()
    # gespielte Toene im Schlussklang pruefen
    y=mix.mean(1);h=int(((s['end']-off)*q+.25)*SR);z=y[h:h+SR//2];F=abs(np.fft.rfft(z*np.hanning(len(z)),131072));fr=np.fft.rfftfreq(131072,1/SR);c=np.zeros(12);u=(fr>70)&(fr<1500);np.add.at(c,(np.round(12*np.log2(fr[u]/440))+69).astype(int)%12,F[u]**2)
    return k,kurz,s['n'],round(L,2),'Schluss',round((s['end']-off)*q,2),'LUFS',e[e.index('I:')+1],'Pk',e[e.index('Peak:')+1],[ 'C C# D D# E F F# G G# A A# B'.split()[i] for i in np.argsort(c)[::-1][:3]]
if __name__=='__main__':
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(lambda a:bau(*a),[(k,z) for k in S for z in(False,True)]):print(*r)

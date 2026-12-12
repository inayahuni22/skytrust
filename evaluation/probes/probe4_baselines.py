"""Exploratory probe (4 of 4), 2026-12-12. Not a check; kept so the numbers in NOTES.md
("Independent-source probe: rss and doppler") can be reproduced.

Per-aircraft rss offset; rss shift vs the aircraft's own last 60 s; within-track
slope of rss vs log10(distance). Uses the half-A receiver fit from probe 3.

Run from the repo root:
    python evaluation/probes/probe4_baselines.py data/raw/adsb_injection/Dataset.csv
"""
import sys, numpy as np, pandas as pd
df = pd.read_csv(sys.argv[1]); R=6371000; RLAT,RLON=40.69,-73.43; K,B=-17.54,-2.8
df["alt"]=df.geoaltitude.fillna(df.baroaltitude)
df=df.dropna(subset=["lat","lon","alt","rss"]); df=df[(df.onground==False)&(df.rss<-20)]
dy=(df.lat-RLAT)*np.pi/180*R; dx=(df.lon-RLON)*np.pi/180*R*np.cos(np.radians(RLAT))
df["d"]=np.hypot(np.hypot(dx,dy),df.alt); df["res"]=df.rss-(K*np.log10(df.d)+B)
L=df[df.label==0]
off=L.groupby("icao24").res.median()
print("legit per-aircraft median offset: std %.1f dB, p1 %.1f p99 %.1f"%(off.std(),off.quantile(.01),off.quantile(.99)))
L=L.join(off.rename("off"),on="icao24"); w=L.res-L.off
print("legit residual after per-aircraft offset: p99 %.2f p99.9 %.2f max %.2f dB"%tuple(np.percentile(abs(w),[99,99.9,100])))
# change at attack onset vs aircraft's own preceding 60 s (stream order, no labels used in baseline)
df=df.sort_values(["icao24","time"])
rows=[]
for ic,g in df.groupby("icao24"):
    t=g.time.values; r=g.res.values; lab=g.label.values
    for i in range(len(g)):
        m=(t<t[i])&(t>=t[i]-60)
        if m.sum()>=3: rows.append((lab[i], lab[m].max()==0 and lab[m].min()==0, r[i]-np.median(r[m])))
S=pd.DataFrame(rows,columns=["label","clean_baseline","shift"])
lg=S[(S.label==0)&S.clean_baseline]; print("legit shift vs own last 60s (clean baseline) n=%d p99 %.2f p99.9 %.2f max %.2f"%(len(lg),*np.percentile(abs(lg["shift"]),[99,99.9,100])))
for lab in [1,2,3]:
    a=S[(S.label==lab)&S.clean_baseline]; print("label",lab,"rows right after legit baseline n=%d, median |shift| %.1f dB"%(len(a),abs(a["shift"]).median()))
# within-track slope: does rss follow distance along the track?
for lab in [0,2]:
    sl=[]
    for ic,g in df[df.label==lab].groupby("icao24"):
        x=np.log10(g.d)
        if len(g)>=10 and x.max()-x.min()>0.15: sl.append(np.polyfit(x,g.rss,1)[0])
    sl=np.array(sl); print("label",lab,"tracks",len(sl),"within-track slope p10/p50/p90", np.percentile(sl,[10,50,90]).round(1))

"""Exploratory probe (3 of 4), 2026-12-12. Not a check; kept so the numbers in NOTES.md
("Independent-source probe: rss and doppler") can be reproduced.

Doppler as a fraction of the physical maximum v/lambda; split-half receiver fit
for rss; feasibility of a global rss residual on attack rows (no tuning).

Run from the repo root:
    python evaluation/probes/probe3_split_half.py data/raw/adsb_injection/Dataset.csv
"""
import sys, numpy as np, pandas as pd
df = pd.read_csv(sys.argv[1]); lam=299792458/1090e6; R=6371000
df["alt"]=df.geoaltitude.fillna(df.baroaltitude)
def dist(D,rlat,rlon):
    dy=(D.lat.values-rlat)*np.pi/180*R; dx=(D.lon.values-rlon)*np.pi/180*R*np.cos(np.radians(rlat))
    return np.hypot(np.hypot(dx,dy),D.alt.values)
L=df[(df.label==0)&(df.onground==False)&(df.rss<-40)].dropna(subset=["lat","lon","alt","rss"])
# doppler as fraction of max possible (v/lambda)
Ld=L.dropna(subset=["doppler","velocity"]); Ld=Ld[Ld.velocity>20]
r=Ld.doppler/(Ld.velocity/lam)
print("legit doppler/(v/lambda): frac |r|>1.05 = %.4f; hist:"%(abs(r)>1.05).mean())
print(np.histogram(r.clip(-1.2,1.2),bins=12,range=(-1.2,1.2))[0])
for lab in [1,2,3]:
    A=df[df.label==lab].dropna(subset=["doppler","velocity"])
    print("label",lab,"corr |doppler| vs speed %.3f"%np.corrcoef(abs(A.doppler),A.velocity)[0,1], "unique doppler values", A.doppler.nunique())
# split-half receiver fit (by aircraft)
ids=L.icao24.unique(); rng=np.random.default_rng(7); rng.shuffle(ids); A=L[L.icao24.isin(ids[:len(ids)//2])]; B=L[~L.icao24.isin(ids[:len(ids)//2])]
best=(0,0,0)
for rlat in np.arange(40.3,41.1,0.01):
    for rlon in np.arange(-73.9,-73.0,0.01):
        c=np.corrcoef(np.log10(dist(A,rlat,rlon)),A.rss)[0,1]
        if c<best[0]: best=(c,rlat,rlon)
print("half A receiver", np.round(best,3))
xa=np.log10(dist(A,*best[1:])); k,b=np.polyfit(xa,A.rss,1)
ra=A.rss-(k*xa+b); tol=np.percentile(abs(ra),99.9)
xb=np.log10(dist(B,*best[1:])); rb=B.rss-(k*xb+b)
print("fit A: rss = %.2f log10(d) + %.1f; |resid| p99 %.2f p99.9 %.2f dB; half B p99.9 %.2f, max %.2f"%(k,b,np.percentile(abs(ra),99),tol,np.percentile(abs(rb),99.9),abs(rb).max()))
print("distance km p1/p50/p99", np.percentile(dist(L,*best[1:]),[1,50,99]).round(-2)/1e3)
# feasibility on attacks (no tuning): residual of attack rows vs fitted model
for lab in [1,2,3]:
    T=df[df.label==lab].dropna(subset=["lat","lon","alt","rss"])
    rt=T.rss-(k*np.log10(dist(T,*best[1:]))+b)
    print("label",lab,"n",len(T),"median resid %.1f dB, |resid|>%.1f (p99.9*1.5): %.1f%%"%(rt.median(),tol*1.5,100*(abs(rt)>tol*1.5).mean()))

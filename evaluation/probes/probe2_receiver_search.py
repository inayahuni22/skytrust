"""Exploratory probe (2 of 4), 2026-12-12. Not a check; kept so the numbers in NOTES.md
("Independent-source probe: rss and doppler") can be reproduced.

Wider receiver search: doppler vs radial velocity (no fit anywhere) and rss vs
log10(distance) (strong fit near 40.70 N, 73.45 W).

Run from the repo root:
    python evaluation/probes/probe2_receiver_search.py data/raw/adsb_injection/Dataset.csv
"""
import sys, numpy as np, pandas as pd
df = pd.read_csv(sys.argv[1])
L0 = df[df.label==0].copy()
L0["alt"]=L0.geoaltitude.fillna(L0.baroaltitude)
L = L0.dropna(subset=["lat","lon","velocity","heading","rss","doppler","alt"])
L = L[(L.onground==False)]
print("usable airborne legit", len(L))
R=6371000
def geom(rlat,rlon,D=L):
    dy=(D.lat.values-rlat)*np.pi/180*R
    dx=(D.lon.values-rlon)*np.pi/180*R*np.cos(np.radians(rlat))
    d=np.hypot(dx,dy)+1e-6
    h=np.radians(D.heading.values)
    vr=-(D.velocity.values*np.sin(h)*dx+D.velocity.values*np.cos(h)*dy)/d
    return d,vr
best=(0,0,0)
for rlat in np.arange(38.5,43.0,0.05):
    for rlon in np.arange(-77.0,-71.0,0.05):
        d,vr=geom(rlat,rlon); c=np.corrcoef(vr,L.doppler.values)[0,1]
        if abs(c)>abs(best[0]): best=(c,rlat,rlon)
print("widest-grid best doppler~vr corr", np.round(best,3))
print("corr |doppler| vs speed", np.corrcoef(abs(L.doppler),L.velocity)[0,1].round(3))
print("corr doppler vs velocity", np.corrcoef(L.doppler,L.velocity)[0,1].round(3))
# within-aircraft: doppler jitter on straight steady segments
L=L.sort_values(["icao24","time"])
g=L.groupby("icao24")
dh=abs(((g.heading.diff()+180)%360)-180); dv=abs(g.velocity.diff()); dd=abs(g.doppler.diff())
steady=(dh<1)&(dv<1)
print("doppler step on steady pairs: n=%d p50=%.0f p90=%.0f Hz"%(steady.sum(), dd[steady].median(), dd[steady].quantile(.9)))
# rss vs distance at best location, and positive outliers
print("rss > -40 rows:", (L0.rss>-40).sum(), L0[L0.rss>-40][["icao24","rss"]].head().values.tolist())
Lr=L[L.rss<-40]
for name,(rlat,rlon) in {"doppler-best":best[1:], "traffic centroid":(Lr.lat.mean(),Lr.lon.mean())}.items():
    d,_=geom(rlat,rlon,Lr); d3=np.hypot(d,Lr.alt.values)
    c=np.corrcoef(np.log10(d3),Lr.rss)[0,1]
    print(name, "rss~log10(dist) corr %.3f"%c)
bestr=(0,0,0)
for rlat in np.arange(39.5,42.0,0.05):
    for rlon in np.arange(-75.5,-72.0,0.05):
        d,_=geom(rlat,rlon,Lr); c=np.corrcoef(np.log10(np.hypot(d,Lr.alt.values)),Lr.rss)[0,1]
        if c<bestr[0]: bestr=(c,rlat,rlon)
print("best rss~logdist corr (want strongly negative)", np.round(bestr,3))
d,_=geom(bestr[1],bestr[2],Lr); x=np.log10(np.hypot(d,Lr.alt.values))
k,b=np.polyfit(x,Lr.rss,1); print("slope dB/decade %.1f (free space -20), resid std %.2f dB"%(k,(Lr.rss-(k*x+b)).std()))
# rss smoothness within aircraft
print("rss step consecutive legit p50/p99", np.nanpercentile(abs(g.rss.diff()),[50,99]).round(3))

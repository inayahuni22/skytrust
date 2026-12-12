"""Exploratory probe (1 of 4), 2026-12-12. Not a check; kept so the numbers in NOTES.md
("Independent-source probe: rss and doppler") can be reproduced.

Label counts, missing rss/doppler per label, value ranges; first search for the
receiver location using doppler vs radial velocity (finds none).

Run from the repo root:
    python evaluation/probes/probe1_ranges.py data/raw/adsb_injection/Dataset.csv
"""
import sys, numpy as np, pandas as pd
df = pd.read_csv(sys.argv[1])
print(df.label.value_counts().sort_index())
for c in ["rss","doppler"]:
    print(c, "missing by label:", df.groupby("label")[c].apply(lambda s: s.isna().sum()).to_dict())
    print(df.groupby("label")[c].describe(percentiles=[.01,.5,.99]).round(2))
L = df[df.label==0].dropna(subset=["lat","lon","velocity","heading","rss","doppler"])
print("legit usable", len(L), "aircraft", L.icao24.nunique())
print("lat range", L.lat.min(), L.lat.max(), "lon", L.lon.min(), L.lon.max())
lam = 299792458/1090e6
# grid search receiver location: doppler ~ k * radial velocity (closing speed)
def radial(rlat, rlon):
    R=6371000
    dy=(L.lat.values-rlat)*np.pi/180*R
    dx=(L.lon.values-rlon)*np.pi/180*R*np.cos(np.radians(rlat))
    d=np.hypot(dx,dy)+1e-6
    h=np.radians(L.heading.values)
    vx=L.velocity.values*np.sin(h); vy=L.velocity.values*np.cos(h)
    vr=-(vx*dx+vy*dy)/d   # positive = approaching
    return d, vr
best=None
for rlat in np.arange(40.3,41.3,0.02):
    for rlon in np.arange(-74.5,-73.0,0.02):
        d,vr=radial(rlat,rlon)
        c=np.corrcoef(vr,L.doppler.values)[0,1]
        if best is None or abs(c)>abs(best[0]): best=(c,rlat,rlon)
print("best doppler-vs-radial corr", best)
c,rlat,rlon=best
d,vr=radial(rlat,rlon)
k,b=np.polyfit(vr,L.doppler.values,1); print("doppler = %.3f*vr + %.1f  (1/lambda=%.3f)"%(k,b,1/lam))
res=L.doppler.values-(k*vr+b); print("doppler residual std %.1f p99 abs %.1f"%(res.std(), np.percentile(abs(res),99)))
# (rss vs distance is fitted in probes 2 and 3: the doppler-best location above is
#  meaningless, and NaN altitudes need dropping first.)
# per-aircraft smoothness of rss
g=df[df.label==0].sort_values("time").groupby("icao24")
print("rss step between consecutive legit rows, abs p50/p99:", np.nanpercentile(abs(g.rss.diff()),[50,99]).round(3))
print("doppler step consecutive legit p50/p99:", np.nanpercentile(abs(g.doppler.diff()),[50,99]).round(1))

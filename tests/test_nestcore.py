import sys, math, random
import os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'PanelNester'))
import nestcore as N
# min rect: axis rectangle
r = N.min_area_rect([(0,0),(10,0),(10,4),(0,4)])
assert abs(r[3]-10)<1e-9 and abs(r[4]-4)<1e-9 and abs(r[0])<1e-9, r
# tall rectangle -> long side becomes length, angle 90
r = N.min_area_rect([(0,0),(4,0),(4,10),(0,10)])
assert abs(r[3]-10)<1e-9 and abs(r[4]-4)<1e-9 and abs(r[0]-math.pi/2)<1e-9, r
# rotated 30 deg rectangle 20x5
a=math.radians(30); c,s=math.cos(a),math.sin(a)
pts=[(x*c-y*s+3, x*s+y*c-2) for x,y in [(0,0),(20,0),(20,5),(0,5)]]
r = N.min_area_rect(pts)
assert abs(r[3]-20)<1e-6 and abs(r[4]-5)<1e-6 and abs((r[0]%math.pi)-a)<1e-6, r
# check corners reconstruct
ang,ma,mb,L,W=r; c,s=math.cos(ang),math.sin(ang)
for x,y in pts:
    A=x*c+y*s; B=-x*s+y*c
    assert ma-1e-6<=A<=ma+L+1e-6 and mb-1e-6<=B<=mb+W+1e-6
# L-shape -> bounding
r = N.min_area_rect([(0,0),(30,0),(30,5),(5,5),(5,20),(0,20)])
assert abs(r[3]-30)<1e-6 and abs(r[4]-20)<1e-6, r
# circle-ish
pts=[(10*math.cos(t/50*2*math.pi),10*math.sin(t/50*2*math.pi)) for t in range(50)]
r=N.min_area_rect(pts); assert 19.8<r[3]<20.1 and 19.8<r[4]<20.1, r
# cluster
g=N.cluster_values([0.703,0.75,0.7031,0.5,0.4999,0.25],0.005)
assert [len(x[1]) for x in g]==[1,2,2,1], g
# packing validity random
rnd=random.Random(3)
for trial in range(30):
    items=[dict(name=str(i), l=rnd.uniform(2,47), w=rnd.uniform(2,20), rot_ok=rnd.random()<0.3) for i in range(rnd.randint(1,25))]
    items=[it for it in items if N.fits(it['l'],it['w'],47.25,47.25,it['rot_ok'])]
    sheets=N.pack_best(items,47.25,47.25,0.5,tries=40)
    assert sum(len(s) for s in sheets)==len(items)
    for s in sheets:
        rects=[]
        for it,x,y,rot in s:
            w,h=(it['w'],it['l']) if rot else (it['l'],it['w'])
            assert rot<=it['rot_ok']
            assert x>=-1e-9 and y>=-1e-9 and x+w<=47.25+1e-9 and y+h<=47.25+1e-9,(x,y,w,h)
            for (a,b,c2,d) in rects:
                assert x+w+0.5<=a+1e-9 or a+c2+0.5<=x+1e-9 or y+h+0.5<=b+1e-9 or b+d+0.5<=y+1e-9
            rects.append((x,y,w,h))
print('all core tests pass')

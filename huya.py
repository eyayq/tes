#!/usr/bin/env python3
"""VIPBox M3U Generator"""
from curl_cffi import requests as cr
import re,json,base64,time,threading,os
from bs4 import BeautifulSoup
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.parse import urlparse

B="https://vipbox.ga"
S="https://static.vipbox.ga"
OUT="playlist.m3u"
WIB=timezone(timedelta(hours=7))
H={"User-Agent":"Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36","Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8","Accept-Language":"id-ID,id;q=0.6"}

def b64ok(s):
    if len(s)<20 or len(s)%4==1:return False
    try:base64.b64decode(s,validate=True);return True
    except:return False

def jblock(t,n):
    i=t.find(n)
    if i<0:return None
    s=t.find("{",i)
    if s<0:return None
    d=0;st=False;e=False
    for x in range(s,len(t)):
        c=t[x]
        if e:e=False;continue
        if c=='\\':e=True;continue
        if c=='"':st=not st
        elif not st:
            if c=='{':d+=1
            elif c=='}':
                d-=1
                if d==0:
                    try:return json.loads(t[s:x+1])
                    except:break
    return None

def ismpd(u):return ".mpd" in urlparse(u).path

class V:
    def __init__(s):
        s._l=threading.local();s.pc={};s.uc={};s.oc={};s._lk=threading.Lock();s._pr=set()
    def _s(s):
        if not hasattr(s._l,'x'):
            s._l.x=cr.Session(impersonate="chrome");s._l.x.headers.update(H)
        return s._l.x
    def fetch(s):
        u=f"{B}/livenow-schedule"
        try:r=s._s().get(u,timeout=30);r.raise_for_status()
        except:return[]
        sp=BeautifulSoup(r.text,"html.parser")
        cf=s._cfg(sp)
        if not cf:return[]
        sd=cf.get("scheduleData","");tk=cf.get("fetck_token","")
        try:
            r2=s._s().post(f"{B}/schedule/{sd}/",headers={"fetch-token":tk,"Referer":u,"Origin":B,"Content-Type":"application/json"},timeout=30)
            dt=r2.json()
        except:dt={"links":{}}
        ev=s._ev(sp)
        return s._res(ev,dt)
    def _res(s,evs,dt):
        out=[];lm=dt.get("links",{});sl=dt.get("slugs",{});la=dt.get("linkAppends",{})
        for e in evs:
            eid=e["id"];lk=lm.get(eid,[])
            if not lk:
                pl=dt.get("players",{}).get(eid,[])
                lk=pl if pl else[{"player":"?","lang":"","hd":0}]
            sg=sl.get(eid,eid);gc=la.get(eid,e["gc"])
            for i,l in enumerate(lk,1):
                out.append({"n":e["t"],"g":gc,"l":e["l"],"tm":e["tm"],"p":l.get("player","?"),"lg":l.get("lang",""),"hd":l.get("hd",0),"lu":f"/live/{gc}/{sg}-{i}","ou":e["ou"],"id":eid,"no":i,"gc":gc})
        return out
    def _cfg(s,sp):
        for sc in sp.find_all("script"):
            t=sc.string or sc.get_text()
            if "siteConfig" in t:return jblock(t,"siteConfig")
        return None
    def _ev(s,sp):
        evs=[]
        for d in sp.find_all("details",attrs={"vt-data-events-row":True}):
            a=d.find("a")
            if not a:continue
            t=a.get("title","").strip();eid=a.get("data-bs-target","").lstrip("#")
            if not eid:continue
            hf=a.get("href","");gc="others"
            if hf.startswith("/onair/"):
                p=hf.strip("/").split("/")
                if len(p)>=2:gc=p[1]
            te=d.find("time");tm=None
            if te and te.get("content"):
                try:tm=datetime.fromisoformat(te["content"])
                except:pass
            ic=d.find("i",class_=re.compile(r"vip-box-icon"))
            icl=""
            if ic:
                for c in ic.get("class",[]):
                    if c not in("align-bottom","me-2","vip-box-icon"):icl=c.strip();break
            key=icl if icl else"football"
            evs.append({"t":t,"id":eid,"tm":tm,"ou":hf,"gc":gc,"l":f"{S}/img/home/{key}.webp"})
        return evs
    def _pp(s,e):
        with s._lk:
            if e["id"] in s.oc:return s.oc[e["id"]]
        ap=[]
        if e["ou"]:ap.extend(s._xpage(e["ou"]))
        pl=s._xpage(e["lu"])
        if pl:
            ex={(p["pl"],p["py"])for p in ap}
            for p in pl:
                k=(p["pl"],p["py"])
                if k not in ex:ap.append(p);ex.add(k)
        if ap:
            with s._lk:s.oc[e["id"]]=list(ap)
        return ap
    def _xpage(s,uri):
        with s._lk:
            if uri in s.uc:return s.uc[uri]
        res=[]
        try:
            r=s._s().get(f"{B}{uri}",timeout=30,headers={"Referer":f"{B}/"})
            h=r.text
            sp=BeautifulSoup(h,"html.parser")
            cf=s._cfg(sp) or{}
            for el in sp.find_all(attrs={"data-pldm":True}):
                pl=el.get("data-pldm","");py=el.get("data-play","")
                if pl and py:
                    res.append({"pl":pl,"py":py,"pid":el.get("data-pid","6"),"pn":el.get("data-player","jw"),"gc":el.get("data-gc","american-football"),"cs":cf.get("csrf",""),"ci":cf.get("csrf_ip",""),"se":cf.get("sec_expires",""),"sh":cf.get("sec_hash","")})
            for m in s._wv(h):
                if len(m[1])<20:continue
                if not s._vb(m[1]):continue
                try:
                    d=json.loads(base64.b64decode(m[1]).decode("utf-8",errors="ignore"))
                    res.extend(s._dp(d,cf))
                except:pass
            for m in re.findall(r'(https?://[^\s"\'<>\\]+\.mpd[^\s"\'<>\\]*)',h):
                if"vipbox.ga"not in m:
                    p=urlparse(m)
                    res.append({"pl":p.netloc or"vipbox.ga","py":m,"pid":"6","pn":"direct","gc":"american-football","cs":"","ci":"","se":"","sh":"","du":m})
        except:pass
        seen=set();uniq=[]
        for p in res:
            k=(p.get("pl",""),p.get("py",""))
            if k and k not in seen:seen.add(k);uniq.append(p)
        with s._lk:s.uc[uri]=uniq
        return uniq
    def _wv(s,h):
        ms=re.findall(r"window\.([A-Za-z0-9_\-]+)\s*=\s*['\"]([^'\"]{20,})['\"]",h)
        ms+=re.findall(r"window\[['\"]([A-Za-z0-9_\-]+)['\"]\]\s*=\s*['\"]((?:[^'\"\\]|\\.)*?)['\"]",h,re.DOTALL)
        for m in re.findall(r"(?:var|let|const)\s+([A-Za-z0-9_\-]+)\s*=\s*['\"]([^'\"]{50,})['\"]",h):
            if b64ok(m[1]):ms.append(m)
        return ms
    def _vb(s,x):
        if len(x)%4==1:return False
        try:
            t=base64.b64decode(x,validate=True).decode("utf-8")
            return t.strip().startswith(("{","["))
        except:return False
    def _dp(s,d,cf):
        out=[]
        items=d if isinstance(d,list)else d.get("players",d.get("sources",d.get("streams",[d])))
        if not isinstance(items,list):items=[items]
        for it in items:
            if not isinstance(it,dict):continue
            pl=it.get("pldm","")or it.get("domain","")or it.get("server","")or it.get("host","")
            py=it.get("play","")or it.get("vimg","")or it.get("source","")or it.get("file","")or it.get("url","")
            if not pl and py.startswith("http"):pl=urlparse(py).netloc
            if not pl or not py:continue
            out.append({"pl":pl,"py":py,"pid":str(it.get("pid","6")),"pn":it.get("player","jw"),"gc":it.get("gc",it.get("category","american-football")),"cs":it.get("csrf",cf.get("csrf","")),"ci":it.get("csrf_ip",cf.get("csrf_ip","")),"se":it.get("sec_expires",cf.get("sec_expires","")),"sh":it.get("sec_hash",cf.get("sec_hash",""))})
        return out
    def _gs(s,p):
        if p.get("du"):
            u=p["du"]
            if not ismpd(u):return[]
            return[(u,urlparse(u).netloc or p["pl"],None)]
        if not p.get("py"):return s._dg(p["pl"],p)
        pl=p["pl"];gc=p["gc"];ck=(pl,p["py"])
        with s._lk:
            if ck in s.pc:return list(s.pc[ck])
            if ck in s._pr:iw=False
            else:s._pr.add(ck);iw=True
        if not iw:
            for _ in range(60):
                time.sleep(0.5)
                with s._lk:
                    if ck in s.pc:return list(s.pc[ck])
                    if ck not in s._pr:break
            with s._lk:
                if ck in s.pc:return list(s.pc[ck])
            return[]
        su=[]
        try:
            try:s._s().get(f"https://{pl}/",timeout=10,headers={"Referer":f"{B}/"})
            except:pass
            pd={"pid":p["pid"],"vimg":p["py"],"player":p["pn"],"csrf":p["cs"],"csrf_ip":p["ci"],"expires":p["se"],"sec_hash":p["sh"]}
            pb=base64.b64encode(json.dumps(pd,separators=(",",":")).encode()).decode()
            for pu in[f"https://{pl}/vimpl/{gc}",f"https://{pl}/vimpl"]:
                if su:break
                for a in range(2):
                    try:
                        r=s._s().post(pu,data={"payload":pb},headers={"Content-Type":"application/x-www-form-urlencoded","Origin":B,"Referer":f"{B}/","Sec-Fetch-Site":"cross-site","Sec-Fetch-Mode":"navigate","Sec-Fetch-Dest":"iframe"},timeout=30,allow_redirects=True)
                        h=r.text
                        su.extend(s._xpost(h,pl))
                        if su:break
                        if a<1:time.sleep(1)
                    except:
                        if a<1:time.sleep(1)
        finally:
            with s._lk:s.pc[ck]=tuple(su);s._pr.discard(ck)
        return list(su)
    def _xpost(s,h,pl):
        res=[];drm=None
        cf=s._sk(h)
        if cf:
            src=cf.get("source",{})
            if isinstance(src,dict):
                d=src.get("drm",cf.get("drm",{}))
                if d:
                    ck=d.get("clearkey",[])
                    if ck and isinstance(ck,list):drm=f"{ck[0]['kid']}:{ck[0]['key']}"
            us=cf.get("urlSource","")
            if us and ismpd(us):res.append((us,pl,drm))
        if not drm:
            km=re.search(r'KID="([0-9a-f]{32})"',h)
            km2=re.search(r'KEY="([0-9a-f]{32})"',h)
            if km and km2:drm=f"{km.group(1)}:{km2.group(1)}"
        if not drm:
            m=re.search(r'clearkey[^{]*\{[^}]*kid["\']?\s*[:=]\s*["\']([0-9a-f]{32})["\'][^}]*key["\']?\s*[:=]\s*["\']([0-9a-f]{32})["\']',h,re.DOTALL|re.IGNORECASE)
            if m:drm=f"{m.group(1)}:{m.group(2)}"
        if not res:
            for m in re.findall(r'(https?://[^\s"\'<>\\]+\.mpd[^\s"\'<>\\]*)',h):
                if"vipbox.ga"not in m:
                    res.append((m,urlparse(m).netloc or pl,drm))
        if not res:
            for mn,mv in s._wv(h):
                if len(mv)<20 or not s._vb(mv):continue
                try:
                    d=json.loads(base64.b64decode(mv).decode("utf-8",errors="ignore"))
                    urls=s._ju(d)
                    for u in urls:
                        if ismpd(u):res.append((u,urlparse(u).netloc or pl,drm))
                except:pass
        return res
    def _sk(s,h):
        m=re.search(r'SecKeyPlayerConfig\["(\w+)"\]\s*=\s*\{',h)
        if not m:return None
        bs=m.end()-1;d=0;st=False;e=False
        for i in range(bs,len(h)):
            c=h[i]
            if e:e=False;continue
            if c=='\\':e=True;continue
            if c=='"':st=not st
            elif not st:
                if c=='{':d+=1
                elif c=='}':
                    d-=1
                    if d==0:
                        try:return json.loads(h[bs:i+1])
                        except:break
        return None
    def _ju(s,d):
        u=[]
        def c(o):
            if isinstance(o,str):
                if o.startswith("http")and".mpd"in o:u.append(o)
            elif isinstance(o,dict):
                for k in("file","src","url","dash","source","stream","manifest","sources","playlist"):
                    if k in o:c(o[k])
            elif isinstance(o,list):
                for i in o:c(i)
        c(d);return u
    def _dg(s,pl,p):
        res=[]
        for path in(f"/{p['gc']}",f"/live/{p['gc']}",f"/embed/{p['gc']}","/"):
            try:
                r=s._s().get(f"https://{pl}{path}",timeout=10,headers={"Referer":f"{B}/"})
                if r.status_code==200 and len(r.text)>100:
                    for u,d,drm in s._xpost(r.text,pl):
                        if u and ismpd(u):res.append((u,d,drm))
                    if res:break
            except:continue
        return res
    def _re(s,e):
        pp=s._pp(e)
        if not pp and e.get("tm")and e["tm"]<=datetime.now(WIB):
            time.sleep(5)
            with s._lk:s.oc.pop(e["id"],None)
            pp=s._pp(e)
        if not pp:e["v"]=[];return e
        e["v"]=[];seen=set()
        for p in pp:
            for su,d,dk in s._gs(p):
                if not su or su in seen:continue
                seen.add(su)
                e["v"].append({"pd":d or p["pl"],"ru":su,"dk":dk})
            time.sleep(0.5)
        return e
    def _w(s,es):
        seen=set();uq=[]
        for e in es:
            k=(e["id"],e["no"],e["g"])
            if k not in seen:seen.add(k);uq.append(e)
        uq.sort(key=lambda e:(0,e["tm"])if e["tm"]else(1,datetime.min.replace(tzinfo=timezone.utc)))
        L=["#EXTM3U"];ua=H["User-Agent"];fb="https://bhns.bhns.workers.dev/?url=https://0.now1.tv/CC///CC.php"
        for e in uq:
            parts=[e["n"]]
            if e["lg"]:parts.append(f"[{e['lg']}]")
            if e["hd"]:parts.append("[HD]")
            bn=" ".join(parts)
            if e["tm"]:
                ts=e["tm"].astimezone(WIB).strftime("%d-%m-%Y %H:%M")
                ns=e["tm"]>datetime.now(WIB)
                st="UPCOMING"if ns else"LIVE"
            else:ts="LIVE 24/7";ns=False;st="LIVE"
            vs=e.get("v",[])
            if not vs:continue
            ml=len(vs)>1
            for vi,v in enumerate(vs,1):
                fn=f"Dash | {st} | {bn} | Video {vi} | {ts} WIB"if ml else f"Dash | {st} | {bn} | {ts} WIB"
                dom=v.get("pd","vipbox.ga");og=f"https://{dom}"
                fu=v.get("ru","")
                if ns or"vipbox.ga"in fu or not fu:fu=fb
                gl=f"{S}/img/home/{e['g'].lower().replace(' ','-')}.webp"
                L.append(f"#EXTVLCOPT:http-user-agent={ua}")
                L.append(f"#EXTVLCOPT:http-origin={og}")
                L.append(f"#EXTVLCOPT:http-referrer={og}/")
                L.append("#KODIPROP:inputstream.adaptive.manifest_type=dash")
                dk=v.get("dk")
                if dk:
                    L.append("#KODIPROP:inputstream.adaptive.license_type=org.w3.clearkey")
                    L.append(f"#KODIPROP:inputstream.adaptive.license_key={dk}")
                L.append(f'#EXTINF:-1 tvg-id="{e["g"].lower()}" tvg-name="{fn}" tvg-logo="{gl}" group-title="{e["g"]}",{fn}')
                L.append(fu)
        with open(OUT,"w",encoding="utf-8")as f:f.write("\n".join(L)+"\n")
    def run(s):
        es=s.fetch()
        with ThreadPoolExecutor(max_workers=10)as p:
            fs={p.submit(s._re,e):e for e in es}
            for f in as_completed(fs):
                try:f.result()
                except:fs[f]["v"]=[]
        s._w(es)

if __name__=="__main__":V().run()   

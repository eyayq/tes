#!/usr/bin/env python3
"""VIPBox M3U Generator v10.7 - MPD/DASH Only"""
from curl_cffi import requests as cffi_requests
import re,json,base64,logging,time,threading,os
from bs4 import BeautifulSoup
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.parse import urlparse

B="https://vipbox.ga";S="https://static.vipbox.ga";OUT="playlist.m3u"
WIB=timezone(timedelta(hours=7));TO=30;MW=10;MR=2;RD=0.5
H={"User-Agent":"Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36","Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8","Accept-Language":"id-ID,id;q=0.6"}
G={"nfl":"NFL","ncaaf":"NCAAF","basketball":"Basketball","nba":"Basketball","college-basketball":"Basketball","hockey":"Hockey","khl":"Hockey","nhl":"Hockey","finland":"Hockey","russia":"Hockey","czech-republic":"Hockey","ice-hockey":"Hockey","tennis":"Tennis","davis-cup":"Tennis","golf":"Golf","football":"Football","soccer":"Football","worldcup":"Football","bahrain":"Football","qatar":"Football","romania":"Football","serbia":"Football","slovenia":"Football","bulgaria":"Football","rugby":"Rugby","afl":"AFL","darts":"Darts","mma":"MMA","boxing":"Boxing","fighting":"Fighting","motorsports":"Motorsports","formula-1":"Motorsports","motogp":"Motorsports","nascar":"Motorsports","american-football":"NFL","wwe":"WWE","cycling":"Others","handball":"Others","snooker":"Others","volleyball":"Others","sports":"Others","others":"Others","other-sports":"Others"}
GL={"NFL":"nfl","NCAAF":"ncaaf","Basketball":"basketball","Hockey":"hockey","Tennis":"tennis","Golf":"golf","Football":"soccer","Rugby":"rugby","AFL":"afl","Darts":"darts","MMA":"mma","Boxing":"boxing","Fighting":"fighting","Motorsports":"motorsports","WWE":"wwe","Others":"other-sports"}
logging.basicConfig(level=logging.WARNING,format="%(asctime)s [%(levelname)s] %(message)s",datefmt="%H:%M:%S")
log=logging.getLogger("VIPBox")

def is_b64(s):
    if len(s)<20 or len(s)%4==1: return False
    try: base64.b64decode(s,validate=True); return True
    except: return False

def ejb(t,v):
    i=t.find(v)
    if i==-1: return None
    bs=t.find("{",i)
    if bs==-1: return None
    d=0;ins=False;esc=False
    for i in range(bs,len(t)):
        c=t[i]
        if esc: esc=False; continue
        if c=='\\': esc=True; continue
        if c=='"' and not ins: ins=True
        elif c=='"' and ins: ins=False
        elif not ins:
            if c=='{': d+=1
            elif c=='}':
                d-=1
                if d==0:
                    try: return json.loads(t[bs:i+1])
                    except: break
    return None

def is_mpd(u): return ".mpd" in urlparse(u).path

class VB:
    def __init__(s):
        s._l=threading.local();s.pc={};s.uc={};s.oc={};s._lk=threading.Lock();s._pr=set()
    def _gs(s):
        if not hasattr(s._l,'s'):
            s._l.s=cffi_requests.Session(impersonate="chrome")
            s._l.s.headers.update(H)
        return s._l.s
    def fetch(s):
        u=f"{B}/livenow-schedule"
        try: r=s._gs().get(u,timeout=TO); r.raise_for_status()
        except Exception as e: log.error(f"FAIL:{e}"); return []
        soup=BeautifulSoup(r.text,"html.parser")
        cfg=s._esc(soup)
        if not cfg: log.warning("No siteConfig"); return []
        sd=cfg.get("scheduleData","");tk=cfg.get("fetck_token","")
        try:
            r2=s._gs().post(f"{B}/schedule/{sd}/",headers={"fetch-token":tk,"Referer":u,"Origin":B,"Content-Type":"application/json"},timeout=TO)
            data=r2.json()
        except Exception as e: log.error(f"POST FAIL:{e}"); data={"links":{}}
        ev=s._pe(soup)
        return s._br(ev,data,"Others")
    def _br(s,evs,data,name):
        R=[];lm=data.get("links",{});sl=data.get("slugs",{});la=data.get("linkAppends",{})
        for ev in evs:
            eid=ev["id"];el=lm.get(eid,[])
            if not el: el=data.get("players",{}).get(eid,[{"player":"?","lang":"","hd":0}])
            sg=sl.get(eid,eid);ag=la.get(eid,ev["gc"]);g=G.get(ag,name)
            for i,lk in enumerate(el,1):
                R.append({"name":ev["title"],"group":g,"logo":ev["logo"],"time":ev["time"],"player":lk.get("player","?"),"lang":lk.get("lang",""),"hd":lk.get("hd",0),"live_uri":f"/live/{ag}/{sg}-{i}","onair_uri":ev["onair_uri"],"eid":eid,"link_no":i,"gc":ag})
        return R
    def _esc(s,soup):
        for sc in soup.find_all("script"):
            t=sc.string or sc.get_text()
            if "siteConfig" in t: return ejb(t,"siteConfig")
        return None
    def _pe(s,soup):
        evs=[]
        for d in soup.find_all("details",attrs={"vt-data-events-row":True}):
            a=d.find("a")
            if not a: continue
            title=a.get("title","").strip();eid=a.get("data-bs-target","").lstrip("#")
            if not eid: continue
            href=a.get("href","");gc="others"
            if href.startswith("/onair/"):
                p=href.strip("/").split("/")
                if len(p)>=2: gc=p[1]
            te=d.find("time");et=None
            if te and te.get("content"):
                try: et=datetime.fromisoformat(te["content"])
                except: pass
            ic=d.find("i",class_=re.compile(r"vip-box-icon"))
            icl=""
            if ic:
                for c in ic.get("class",[]):
                    if c not in("align-bottom","me-2","vip-box-icon"): icl=c.strip(); break
            evs.append({"title":title,"id":eid,"time":et,"onair_uri":href,"gc":gc,"logo":s._il(icl)})
        return evs
    def _il(s,c):
        m={"nascar":"motorsports","formula-1":"motorsports","motogp":"motorsports","college-football":"ncaaf","soccer":"football","other-sports":"other-sports","college-basketball":"basketball","nba":"basketball","nfl":"nfl","davis-cup":"tennis","khl":"hockey","nhl":"hockey","worldcup":"football","bahrain":"football","qatar":"football","romania":"football","serbia":"football","slovenia":"football","bulgaria":"football","russia":"hockey","czech-republic":"hockey","finland":"hockey","australia":"basketball","south-korea":"basketball","italy":"basketball","television":"nfl"}
        k=m.get(c,c) if c else "football"
        return f"{S}/img/home/{k}.webp"
    def gpp(s,e):
        with s._lk:
            if e["eid"] in s.oc: return s.oc[e["eid"]]
        ap=[]
        if e["onair_uri"]:
            p=s._eap(e["onair_uri"])
            if p: ap.extend(p)
        pl=s._eap(e["live_uri"])
        if pl:
            ex={(p["pldm"],p["play"]) for p in ap}
            for p in pl:
                k=(p["pldm"],p["play"])
                if k not in ex: ap.append(p); ex.add(k)
        if ap:
            with s._lk: s.oc[e["eid"]]=list(ap)
        return ap
    def _eap(s,uri):
        with s._lk:
            if uri in s.uc: return s.uc[uri]
        url=f"{B}{uri}";res=[]
        try:
            r=s._gs().get(url,timeout=TO,headers={"Referer":f"{B}/"})
            html=r.text
            soup=BeautifulSoup(html,"html.parser")
            cfg=s._esc(soup) or {}
            res.extend(s._eda(soup,cfg))
            res.extend(s._ewv(html,cfg))
            res.extend(s._eip(soup,cfg))
            res.extend(s._edu(html))
            res.extend(s._edua(soup,cfg))
            if not res:
                dom=s._eds(soup)
                if dom: res.append({"pldm":dom,"play":"","pid":"6","player":"jw","gc":"american-football","csrf":cfg.get("csrf",""),"csrf_ip":cfg.get("csrf_ip",""),"sec_expires":cfg.get("sec_expires",""),"sec_hash":cfg.get("sec_hash",""),"_domain_only":True})
        except: pass
        seen=set();uq=[]
        for p in res:
            k=(p.get("pldm",""),p.get("play",""))
            if k and k not in seen: seen.add(k); uq.append(p)
        if not uq: log.warning(f"NO PLAYER DATA in {uri}")
        with s._lk: s.uc[uri]=uq
        return uq
    def _eds(s,soup):
        for sc in soup.find_all("script",src=True):
            src=sc["src"]
            if "sts." in src and "vipbox" not in src:
                n=urlparse(src).netloc
                if n.startswith("sts."): return n[4:]
        return None
    def _eda(s,soup,cfg):
        R=[]
        for el in soup.find_all(attrs={"data-pldm":True}):
            pldm=el.get("data-pldm","");play=el.get("data-play","")
            if not pldm or not play: continue
            R.append({"pldm":pldm,"play":play,"pid":el.get("data-pid","6"),"player":el.get("data-player","jw"),"gc":el.get("data-gc","american-football"),"csrf":cfg.get("csrf",""),"csrf_ip":cfg.get("csrf_ip",""),"sec_expires":cfg.get("sec_expires",""),"sec_hash":cfg.get("sec_hash","")})
        return R
    def _ewv(s,html,cfg):
        R=[];seen=set()
        for vn,val in s._fwv(html):
            if vn in seen or len(val)<20: continue
            seen.add(vn)
            if not s._vbj(val): continue
            try:
                d=base64.b64decode(val);t=d.decode("utf-8",errors="ignore");data=json.loads(t)
            except: continue
            R.extend(s._pdp(data,cfg))
        return R
    def _vbj(s,sv):
        if len(sv)%4==1: return False
        try:
            d=base64.b64decode(sv,validate=True);t=d.decode("utf-8")
            return t.strip().startswith(("{","["))
        except: return False
    def _fwv(s,html):
        M=[]
        M+=re.findall(r"window\.([A-Za-z0-9_\-]+)\s*=\s*['\"]([^'\"]{20,})['\"]",html)
        for n,v in re.findall(r"window\[['\"]([A-Za-z0-9_\-]+)['\"]\]\s*=\s*['\"]((?:[^'\"\\]|\\.)*?)['\"]",html,re.DOTALL):
            if len(v.strip())>=20: M.append((n,v.strip()))
        for n,v in re.findall(r"(?:var|let|const)\s+([A-Za-z0-9_\-]+)\s*=\s*['\"]([^'\"]{50,})['\"]",html):
            if is_b64(v): M.append((n,v))
        return M
    def _eip(s,soup,cfg):
        R=[]
        for fr in soup.find_all("iframe"):
            src=fr.get("src","") or fr.get("data-src","")
            if not src: continue
            full=src if "://" in src else f"https://{src}"
            p=urlparse(full)
            if p.netloc and "vipbox" not in p.netloc:
                R.append({"pldm":p.netloc,"play":full,"pid":"6","player":"iframe","gc":"american-football","csrf":cfg.get("csrf",""),"csrf_ip":cfg.get("csrf_ip",""),"sec_expires":cfg.get("sec_expires",""),"sec_hash":cfg.get("sec_hash","")})
        return R
    def _edu(s,html):
        R=[];seen=set()
        for m in re.findall(r'(https?://[^\s"\'<>\\]+\.(?:mpd)(?:[^\s"\'<>\\]*)?)',html):
            if "vipbox.ga" in m or m in seen: continue
            seen.add(m);p=urlparse(m)
            R.append({"pldm":p.netloc or "vipbox.ga","play":m,"pid":"6","player":"direct","gc":"american-football","csrf":"","csrf_ip":"","sec_expires":"","sec_hash":"","_direct_url":m})
        return R
    def _edua(s,soup,cfg):
        R=[]
        for at in("data-src","data-url","data-href","data-stream","data-video","data-file"):
            for el in soup.find_all(attrs={at:True}):
                u=el.get(at,"")
                if not u or not u.startswith("http") or "vipbox.ga" in u or ".mpd" not in u: continue
                p=urlparse(u)
                if p.netloc: R.append({"pldm":p.netloc,"play":u,"pid":"6","player":"data_attr","gc":"american-football","csrf":cfg.get("csrf",""),"csrf_ip":cfg.get("csrf_ip",""),"sec_expires":cfg.get("sec_expires",""),"sec_hash":cfg.get("sec_hash",""),"_direct_url":u})
        return R
    def _pdp(s,data,cfg):
        R=[]
        if isinstance(data,list):
            for it in data:
                if isinstance(it,dict):
                    p=s._dtp(it,cfg)
                    if p: R.append(p)
        elif isinstance(data,dict):
            for k in("players","sources","streams"):
                if k in data and isinstance(data[k],list):
                    for it in data[k]:
                        if isinstance(it,dict):
                            p=s._dtp(it,cfg)
                            if p: R.append(p)
                    break
            else:
                p=s._dtp(data,cfg)
                if p: R.append(p)
        return R
    def _dtp(s,d,cfg):
        pldm=d.get("pldm","") or d.get("domain","") or d.get("server","") or d.get("host","") or d.get("pldm_domain","") or d.get("embed_domain","")
        play=d.get("play","") or d.get("vimg","") or d.get("source","") or d.get("file","") or d.get("url","") or d.get("embed_url","") or d.get("iframe_src","")
        if not pldm and play.startswith("http"): pldm=urlparse(play).netloc
        if not pldm or not play: return None
        return {"pldm":pldm,"play":play,"pid":str(d.get("pid","6")),"player":d.get("player","jw"),"gc":d.get("gc",d.get("category","american-football")),"csrf":d.get("csrf",cfg.get("csrf","")),"csrf_ip":d.get("csrf_ip",cfg.get("csrf_ip","")),"sec_expires":d.get("sec_expires",cfg.get("sec_expires","")),"sec_hash":d.get("sec_hash",cfg.get("sec_hash",""))}
    def gsp(s,params):
        if params.get("_direct_url"):
            u=params["_direct_url"]
            if not is_mpd(u): return []
            return[(u,urlparse(u).netloc or params["pldm"],None)]
        if params.get("_domain_only") or not params.get("play"): return s._tdg(params["pldm"],params)
        pldm=params["pldm"];gc=params["gc"];ck=(pldm,params["play"])
        with s._lk:
            if ck in s.pc: return list(s.pc[ck])
            if ck in s._pr: iw=False
            else: s._pr.add(ck); iw=True
        if not iw:
            for _ in range(60):
                time.sleep(0.5)
                with s._lk:
                    if ck in s.pc: return list(s.pc[ck])
                    if ck not in s._pr: break
            with s._lk:
                if ck in s.pc: return list(s.pc[ck])
            return[]
        su=[];fnm=False
        try:
            try: s._gs().get(f"https://{pldm}/",timeout=10,headers={"Referer":f"{B}/"})
            except: pass
            pd={"pid":params["pid"],"vimg":params["play"],"player":params["player"],"csrf":params["csrf"],"csrf_ip":params["csrf_ip"],"expires":params["sec_expires"],"sec_hash":params["sec_hash"]}
            pb=base64.b64encode(json.dumps(pd,separators=(",",":")).encode()).decode()
            for pu in(f"https://{pldm}/vimpl/{gc}",f"https://{pldm}/vimpl"):
                if su: break
                for a in range(MR):
                    try:
                        r=s._gs().post(pu,data={"payload":pb},headers={"Content-Type":"application/x-www-form-urlencoded","Origin":B,"Referer":f"{B}/","Sec-Fetch-Site":"cross-site","Sec-Fetch-Mode":"navigate","Sec-Fetch-Dest":"iframe"},timeout=TO,allow_redirects=True)
                        raw=s._esp(r.text,pldm)
                        for u,d,drm in raw:
                            if not u: continue
                            if is_mpd(u): su.append((u,d,drm))
                            else: fnm=True
                        if su: break
                        if a<MR-1: time.sleep(1)
                    except:
                        if a<MR-1: time.sleep(1)
            if fnm and not su:
                with s._lk: s.pc[ck]=tuple(su); s._pr.discard(ck)
                return list(su)
            if not su: su=s._tdg(pldm,params)
        finally:
            with s._lk: s.pc[ck]=tuple(su); s._pr.discard(ck)
        return list(su)
    def _esp(s,html,pldm):
        R=[];cfg=s._psc(html);drm=None
        if cfg:
            drm=s._gd(cfg)
            us=cfg.get("urlSource","")
            if us and is_mpd(us): R.append((us,pldm,drm))
        if not drm:
            km=re.search(r'KID="([0-9a-f]{32})"',html);km2=re.search(r'KEY="([0-9a-f]{32})"',html)
            if km and km2: drm=f"{km.group(1)}:{km2.group(1)}"
        if not drm: drm=s._gdh(html)
        if not R:
            for m in re.findall(r'(https?://[^\s"\'<>\\]+\.(?:mpd)[^\s"\'<>\\]*)',html):
                if "vipbox.ga" not in m: R.append((m,urlparse(m).netloc or pldm,drm))
        if not R:
            for u,d,d2 in s._ewvs(html,pldm): R.append((u,d,d2 or drm))
        if not R:
            pc=s._fpc(html)
            if pc:
                for u,d,d3 in s._esc2(pc,pldm): R.append((u,d,d3 or drm))
        if not R:
            for u,d in s._esh(html,pldm): R.append((u,d,drm))
        return R
    def _gdh(s,html):
        m=re.search(r'clearkey[^{]*\{[^}]*kid["\']?\s*[:=]\s*["\']([0-9a-f]{32})["\'][^}]*key["\']?\s*[:=]\s*["\']([0-9a-f]{32})["\']',html,re.DOTALL|re.IGNORECASE)
        return f"{m.group(1)}:{m.group(2)}" if m else None
    def _psc(s,html):
        m=re.search(r'SecKeyPlayerConfig\["(\w+)"\]\s*=\s*\{',html)
        if not m: return None
        pid=m.group(1);bs=m.end()-1;d=0;ins=False;esc=False
        for i in range(bs,len(html)):
            c=html[i]
            if esc: esc=False; continue
            if c=='\\': esc=True; continue
            if c=='"' and not ins: ins=True
            elif c=='"' and ins: ins=False
            elif not ins:
                if c=='{': d+=1
                elif c=='}':
                    d-=1
                    if d==0:
                        try:
                            cfg=json.loads(html[bs:i+1]);cfg["_player_id"]=pid;return cfg
                        except: break
        return None
    def _ewvs(s,html,pldm):
        R=[]
        for vn,val in s._fwv(html):
            if len(val)<20 or not s._vbj(val): continue
            try:
                d=base64.b64decode(val);t=d.decode("utf-8",errors="ignore");data=json.loads(t)
            except: continue
            urls=s._eujs(data)
            for u in urls:
                if is_mpd(u): R.append((u,urlparse(u).netloc or pldm,None))
            if not urls:
                for u in re.findall(r'(https?://[^\s"\'<>\\]+\.(?:mpd)(?:[^\s"\'<>\\]*)?)',t):
                    if "vipbox.ga" not in u: R.append((u,urlparse(u).netloc or pldm,None))
        return R
    def _eujs(s,data):
        U=[]
        def _c(o):
            if isinstance(o,str):
                if o.startswith("http") and ".mpd" in o: U.append(o)
            elif isinstance(o,dict):
                for k in("file","src","url","dash","source","stream","manifest"):
                    if k in o: _c(o[k])
                if "sources" in o: _c(o["sources"])
                if "playlist" in o: _c(o["playlist"])
            elif isinstance(o,list):
                for i in o: _c(i)
        _c(data); return U
    def _fpc(s,html):
        for n in("STUDY_CONFIG","PLAYER_CONFIG","playerConfig","JWPLAYER_CONFIG","jwConfig","videoConfig","VIDEO_CONFIG"):
            c=ejb(html,n)
            if c: return c
        return None
    def _esc2(s,cfg,pldm):
        R=[];src=cfg.get("source","") or cfg.get("sources","") or cfg.get("file","")
        def _add(u):
            if u.startswith("http") and ".mpd" in u: R.append((u,urlparse(u).netloc or pldm,s._gd(cfg)))
        if isinstance(src,str): _add(src)
        elif isinstance(src,dict):
            for k in("dash","url","file","src","mpd"):
                if k in src and src[k]: _add(src[k])
        elif isinstance(src,list):
            for it in src:
                if isinstance(it,str): _add(it)
                elif isinstance(it,dict):
                    for k in("src","file","url","dash"):
                        if k in it and it[k]: _add(it[k])
        for k in("dash","url","file","src","stream_url"):
            if k in cfg and isinstance(cfg[k],str): _add(cfg[k])
        return R
    def _gd(s,cfg):
        src=cfg.get("source",{})
        if isinstance(src,dict):
            drm=src.get("drm",cfg.get("drm",{}))
            if drm:
                ck=drm.get("clearkey",[])
                if ck and isinstance(ck,list): return f"{ck[0]['kid']}:{ck[0]['key']}"
        return None
    def _esh(s,html,pldm):
        R=[];seen=set()
        for m in re.findall(r'"(https?://[^"]+\.mpd[^"]*)"|\'(https?://[^\']+\.mpd[^\']*)\'',html):
            u=m[0] or m[1]
            if "vipbox.ga" in u or u in seen: continue
            seen.add(u);R.append((u,urlparse(u).netloc or pldm))
        return R
    def _tdg(s,pldm,params):
        R=[]
        for pth in(f"/{params['gc']}",f"/live/{params['gc']}",f"/embed/{params['gc']}","/"):
            try:
                r=s._gs().get(f"https://{pldm}{pth}",timeout=10,headers={"Referer":f"{B}/"})
                if r.status_code==200 and len(r.text)>100:
                    for u,d,drm in s._esp(r.text,pldm):
                        if u and is_mpd(u): R.append((u,d,drm))
                    if R: break
            except: continue
        return R
    def res(s,e):
        pl=s.gpp(e)
        if not pl and e.get("time") and e["time"]<=datetime.now(WIB):
            time.sleep(5)
            with s._lk: s.oc.pop(e["eid"],None)
            pl=s.gpp(e)
        if not pl: e["videos"]=[]; return e
        e["videos"]=[];seen=set()
        for p in pl:
            pp=dict(p);pp['_live_uri']=e['live_uri'].lstrip('/');pp['_onair_uri']=e['onair_uri'].lstrip('/') if e['onair_uri'] else'';pp['_event_time']=e.get('time')
            for su,d,dk in s.gsp(pp):
                if not su or su in seen: continue
                seen.add(su);e["videos"].append({"player_domain":d or p["pldm"],"resolved_url":su,"drm_key":dk})
            time.sleep(RD)
        return e
    def wm3u(s,entries):
        seen=set();uq=[]
        for e in entries:
            k=(e["eid"],e["link_no"],e["group"])
            if k not in seen: seen.add(k); uq.append(e)
        uq.sort(key=lambda e:(0,e["time"]) if e["time"] else(1,datetime.min.replace(tzinfo=timezone.utc)))
        L=["#EXTM3U"];ua=H["User-Agent"];fb="https://bhns.bhns.workers.dev/?url=https://0.now1.tv/CC///CC.php"
        rc=0;tv=0
        for e in uq:
            parts=[e["name"]]
            if e["lang"]: parts.append(f"[{e['lang']}]")
            if e["hd"]: parts.append("[HD]")
            bn=" ".join(parts)
            if e["time"]:
                wib=e["time"].astimezone(WIB);ts=wib.strftime("%d-%m-%Y %H:%M")
                st="LIVE" if e["time"]<=datetime.now(WIB) else"UPCOMING"
                ns=e["time"]>datetime.now(WIB)
            else: ts="LIVE 24/7";st="LIVE";ns=False
            vids=e.get("videos",[])
            if not vids: continue
            ml=len(vids)>1
            for vi,v in enumerate(vids,1):
                fn=f"Dash | {st} | {bn} | Video {vi} | {ts} WIB" if ml else f"Dash | {st} | {bn} | {ts} WIB"
                dom=v.get("player_domain","vipbox.ga");org=f"https://{dom}"
                fu=v.get("resolved_url","")
                if ns or "vipbox.ga" in fu or not fu: fu=fb
                else: rc+=1
                tv+=1
                gl=f"{S}/img/home/{GL.get(e['group'],'other-sports')}.webp"
                L.append(f"#EXTVLCOPT:http-user-agent={ua}")
                L.append(f"#EXTVLCOPT:http-origin={org}")
                L.append(f"#EXTVLCOPT:http-referrer={org}/")
                L.append("#KODIPROP:inputstream.adaptive.manifest_type=dash")
                drm=v.get("drm_key")
                if drm:
                    L.append("#KODIPROP:inputstream.adaptive.license_type=org.w3.clearkey")
                    L.append(f"#KODIPROP:inputstream.adaptive.license_key={drm}")
                L.append(f'#EXTINF:-1 tvg-id="{e["group"].lower()}" tvg-name="{fn}" tvg-logo="{gl}" group-title="{e["group"]} [vip tes]",{fn}')
                L.append(fu)
        with open(OUT,"w",encoding="utf-8") as f: f.write("\n".join(L)+"\n")
    def run(s):
        ae=s.fetch()
        with ThreadPoolExecutor(max_workers=MW) as pool:
            futs={pool.submit(s.res,e):e for e in ae}
            for f in as_completed(futs):
                try: f.result()
                except Exception as ex: futs[f]["videos"]=[]; log.warning(f"fail:{ex}")
        s.wm3u(ae)

if __name__=="__main__": VB().run()   

"""Produce a short-lived, public, Singapore-wide 23% fuel offer feed."""
import datetime as dt
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

SG = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(SG)
ROOTS = {
    "Esso": "https://www.aster.com.sg/esso/promotions",
    "Shell": "https://www.shell.com.sg/rewards-and-savings.model.json",
    "SPC": "https://www.spc.com.sg/",
    "Caltex": "https://www.caltex.com/sg/rewards-and-offers/promotions.html",
    "Spill": "https://spill.sg/deals/petrol",
    "SingPromos": "https://singpromos.com/motor-vehicles/",
}
MEMBERS = {"Esso": r"smiles", "Shell": r"shell go\+", "SPC": "spc&u", "Caltex": "link rewards"}
HOSTS = {urlsplit(v).hostname:k for k,v in ROOTS.items()}
HOSTS.update({k.removeprefix("www."):v for k,v in list(HOSTS.items())})
FAIL = set()

def site(url):
    p = urlsplit(url)
    if p.scheme == "https" and p.netloc == p.hostname:
        return HOSTS.get(p.hostname)

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if site(req.full_url) != site(newurl):
            raise ValueError("Unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class Page(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url, self.words, self.links, self.images = url, [], [], []
        self.skip = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script","style","noscript"):
            self.skip = True
        if tag in ("a","img"):
            u = urljoin(self.url, a.get("href" if tag=="a" else "src") or "")
            if site(u):
                (self.links if tag=="a" else self.images).append(u.split("#")[0])
    def handle_endtag(self, tag):
        if tag in ("script","style","noscript"):
            self.skip = False
    def handle_data(self, data):
        if not self.skip:
            self.words.append(data)

def download(url):
    with build_opener(SafeRedirect).open(Request(url,headers={"User-Agent":"PumpMath/1.0 Singapore petrol offer checker"}), timeout=18) as r:
        raw = r.read(6000001)
        if len(raw)>6000000:
            raise ValueError("Oversize")
        if r.headers.get_content_type() in ("image/jpeg","image/png","image/webp"):
            return subprocess.run(["tesseract","stdin","stdout"],input=raw,stdout=subprocess.PIPE,
                                  check=True,timeout=22).stdout.decode()
        page = Page(url)
        if url.endswith(".model.json"):
            def visit(obj):
                if isinstance(obj,dict):
                    for val in obj.values(): visit(val)
                elif isinstance(obj,list):
                    for val in obj: visit(val)
                elif isinstance(obj,str):
                    if obj.startswith("https://www.shell.com.sg/") and obj.endswith(".html"):
                        page.links.append(obj)
                    elif "<" in obj or " " in obj:
                        page.feed(obj)
            visit(json.loads(raw))
        else:
            page.feed(raw.decode("utf8","replace"))
        return page

def dates(t):
    # Explicit year and bounded windows only. Reject ambiguous start/end times.
    matches = re.findall(r"\b(\d{1,2})\s*([a-z]{3,9})?\s*(?:[-–—]|to)\s*(\d{1,2})\s+([a-z]{3,9})\s+(20\d\d)\b",t)
    windows=set()
    for d,m,e,n,y in matches:
        try:
            parse=lambda a,b:dt.datetime.strptime(a+b[:3]+y,"%d%b%Y").replace(tzinfo=SG)
            start,end=parse(d,m or n),parse(e,n)+dt.timedelta(days=1)
            if dt.timedelta(0)<end-start<=dt.timedelta(days=14):
                windows.add((start,end))
        except ValueError:
            pass
    if len(windows)!=1:
        return
    start,end=windows.pop()
    clocks=re.findall(r"\b(\d{1,2})(?:[:.]?(\d\d))?\s*(am|pm|h|hrs)\b",t)
    if clocks:
        if len(clocks)!=2:
            return
        def minutes(x):
            hour,minute,suffix=x
            h=int(hour)
            if suffix in ("am","pm"):
                h=h%12+12*(suffix=="pm")
            return dt.timedelta(hours=h,minutes=int(minute or 0))
        start+=minutes(clocks[0])
        last=minutes(clocks[1])
        end+=last-dt.timedelta(days=1) if last!=dt.timedelta(minutes=1439) else dt.timedelta()
    if start<=NOW<end:
        return start,end

def verify(brand,url,body):
    t=" ".join(body.lower().split())
    if site(url)!=brand or not re.search(MEMBERS[brand],t):
        return
    if not re.search(r"\b23\s*%\s*(?:off|(?:instant )?(?:fuel )?discount)",t):
        return
    if re.search(r"up to 23|star driver|selected stations|participating stations|invite.only|minimum (?:fuel |net )?(?:spend|purchase)|phv only|new members only|selected members|selected cards|exclusive to (?:taxi|private)",t):
        return
    if not re.search(r"all (?:esso |shell |spc |caltex )?(?:service |petrol )?stations|islandwide",t):
        return
    if not re.search(r"all (?:modes of payment|payment (?:modes|methods)|bank cards|credit (?:and|or|/) debit cards)",t):
        return
    if len(t)>12000 or re.search(r"(?:up to|additional)\s+23\s*%|minimum spend|invitation only|weekdays only|weekends only|selected outlets|selected customers|selected grades|selected fuel|fleet only",t):
        return
    window=dates(t)
    if not window:
        return
    grades=[]
    if re.search(r"all (?:grades of )?(?:synergy |shell |techron®? )?(?:petrol|fuel)|both petrol and diesel",t):
        grades=["92","95","98","Premium"]
    elif re.search(r"(?:fuel|petrol|synergy|fuelsave) 95\b",t):
        grades=["95"]
    if "petrol and diesel" in t:
        grades.append("Diesel")
    if not grades or re.search(r"excluding (?:synergy|v-power|diesel|petrol)|except (?:diesel|petrol)",t):
        return
    return dict(brand=brand,rate=23,start=window[0].isoformat(),end=window[1].isoformat(),grades=grades,url=url.replace(".model.json",".html"))

def scan(url):
    key=site(url)
    try:
        page=download(url)
        if isinstance(page,str):
            return [],verify(key,url,page)
        if not page.words:
            FAIL.add(key)
        if key in MEMBERS:
            hit=verify(key,url," ".join(page.words))
            if hit:
                return [],hit
        links=[]
        for u in page.links:
            dest=site(u)
            if dest in MEMBERS and (key==dest or key not in MEMBERS):
                if re.search("23|weekend|holiday|christmas|fuel-off|fuel-discount|fuel-savings",u,re.I) or key not in MEMBERS and "promo" in u:
                    links.append(u.replace(".html",".model.json") if dest=="Shell" and u.endswith(".html") else u)
            elif key==dest and key not in MEMBERS and "23" in u and re.search("shell|esso|spc|caltex",u,re.I):
                links.append(u)
        if key in MEMBERS:
            links.extend(u for u in page.images if site(u)==key and re.search(r"23[-_%]|23off|weekend|tc[s-]|t.c-|holiday|christmas",u,re.I))
        return list(dict.fromkeys(links))[:7],None
    except Exception as exc:
        print(key,type(exc).__name__,flush=True)
        FAIL.add(key)
        return [],None

def main():
    queue=list(ROOTS.values())
    seen=set()
    offers={}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for _ in range(4):
            batch=[u for u in dict.fromkeys(queue) if u not in seen][:18]
            seen.update(batch)
            queue=[]
            for links,hit in pool.map(scan,batch):
                queue.extend(links)
                if hit:
                    offers[hit["brand"]]=hit
    print(len(seen),"resources checked",list(offers),"partial",sorted(FAIL))
    data=dict(checkedAt=NOW.isoformat(timespec="seconds"),partial=sorted(FAIL),offers=list(offers.values()))
    Path("promotions.json").write_text(json.dumps(data,indent=2)+"\n")

if __name__=="__main__":
    main()

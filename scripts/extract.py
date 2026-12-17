"""Export the observed Pacdora SVG DOM to grouped editable SVG."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import math
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

class DOM(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items=[]
        self.text=None
        self.in_foreign=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="foreignobject": self.in_foreign+=1
        if tag=="text" and not self.in_foreign:
            self.text={"tag":tag,"attrs":a,"text":""}
            self.items.append(self.text)
        elif tag in ("svg","path","line") and not self.in_foreign:
            self.items.append({"tag":tag,"attrs":a,"text":""})
    def handle_endtag(self,tag):
        if tag=="text": self.text=None
        if tag=="foreignobject": self.in_foreign=max(0,self.in_foreign-1)
    def handle_data(self,data):
        if self.text is not None: self.text["text"]+=data

def convert(source,output,padding=4):
    dom=DOM();dom.feed(source)
    svg=next((i["attrs"] for i in dom.items if i["tag"]=="svg"),{})
    try:
        w,h=float(svg["width"]),float(svg["height"])
        if not all(math.isfinite(v) and v>0 for v in (w,h)): raise ValueError()
    except (KeyError,ValueError,TypeError):
        raise ValueError("Expected numeric width and height on the outer SVG.")
    if padding<0: raise ValueError("Padding must be nonnegative.")
    ns="http://www.w3.org/2000/svg"
    ET.register_namespace("",ns)
    def node(tag,attrs): return ET.Element("{"+ns+"}"+tag,attrs)
    root=node("svg",{"width":f"{w+2*padding:.8f}mm","height":f"{h+2*padding:.8f}mm",
        "viewBox":f"{-3.5-padding} {-3.5-padding} {w+2*padding} {h+2*padding}"})
    counts={}
    for color,name in [("#46ba00","bleed"),("#2028b0","cut")]:
        matches=[i["attrs"] for i in dom.items if i["tag"]=="path" and (i["attrs"].get("stroke") or "").lower()==color and i["attrs"].get("d")]
        if not matches: raise ValueError("Missing "+name+" path. Inspect the DOM.")
        group=node("g",{"id":name});root.append(group)
        for a in matches:
            attrs={"d":a["d"],"stroke":color,"fill":"none","stroke-width":"0.25","stroke-linejoin":"round"}
            if a.get("transform"): attrs["transform"]=a["transform"]
            group.append(node("path",attrs))
        counts[name]=len(matches)
    group=node("g",{"id":"crease"});root.append(group)
    for i in dom.items:
        a=i["attrs"]
        if i["tag"]=="line" and (a.get("stroke") or "").lower()=="#fa0000":
            group.append(node("line",{**{k:a[k] for k in ("x1","y1","x2","y2")},"stroke":"#fa0000","stroke-width":"0.18","stroke-dasharray":"0.5 0.35"}))
    counts["crease"]=len(group)
    if not len(group): raise ValueError("Missing crease lines.")
    group=node("g",{"id":"dimensions"});root.append(group)
    for i in dom.items:
        a=i["attrs"]
        if i["tag"]=="path" and a.get("stroke")=="var(--primary-color)" and a.get("d"):
            group.append(node("path",{"d":a["d"],"fill":"#168aff","stroke":"#168aff","stroke-width":a.get("stroke-width","0.2")}))
        if i["tag"]=="text" and i["text"].strip().endswith("mm"):
            t=node("text",{"transform":a.get("transform",""),"fill":"#168aff","font-size":a.get("font-size","3"),"font-family":"Arial","text-anchor":"middle","dominant-baseline":"middle"})
            t.text=i["text"].strip();group.append(t)
    data=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    ET.fromstring(data)
    # Measure the exported geometry in user units. Inkscape uses 96 px/in.
    if shutil.which("inkscape"):
        root.set("width",f"{w}px")
        root.set("height",f"{h}px")
        root.set("viewBox",f"0 0 {w} {h}")
        with tempfile.TemporaryDirectory() as tmp:
            probe=Path(tmp)/"probe.svg"
            probe.write_bytes(ET.tostring(root,encoding="utf-8",xml_declaration=True))
            result=subprocess.run(["inkscape",str(probe),"--query-all"],capture_output=True,text=True,check=True)
        boxes=[]
        for line in result.stdout.splitlines():
            fields=line.split(",")
            if len(fields)==5 and fields[0] in ("bleed","cut","crease","dimensions"):
                x,y,bw,bh=map(float,fields[1:])
                if bw>0 and bh>0: boxes.append((x,y,x+bw,y+bh))
        if not boxes: raise ValueError("Could not measure exported geometry.")
        x=min(b[0] for b in boxes)-padding
        y=min(b[1] for b in boxes)-padding
        width=max(b[2] for b in boxes)+padding-x
        height=max(b[3] for b in boxes)+padding-y
        root.set("viewBox",f"{x} {y} {width} {height}")
        root.set("width",f"{width:.6f}mm")
        root.set("height",f"{height:.6f}mm")
        data=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    else:
        print("Warning: Inkscape unavailable; verify canvas bounds before delivery.")
    ET.fromstring(data)
    Path(output).write_bytes(data)
    return counts

def main():
    p=argparse.ArgumentParser()
    p.add_argument("input",help="HTML file, or exact open page URL with --cdp")
    p.add_argument("output")
    p.add_argument("--cdp",help="Authorized Chromium CDP endpoint (requires playwright)")
    args=p.parse_args()
    if args.cdp:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.connect_over_cdp(args.cdp)
            pages=[page for ctx in browser.contexts for page in ctx.pages if page.url==args.input]
            if len(pages)!=1: raise ValueError("Expected one matching open page.")
            text=pages[0].locator("#knife-traditional > svg").evaluate("(el) => el.outerHTML")
    else: text=Path(args.input).read_text(encoding="utf-8-sig")
    print(convert(text,args.output))
if __name__=="__main__": main()

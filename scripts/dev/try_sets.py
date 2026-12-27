"""Does the model understand the draft of `sets` for generate_image (docs/TODO.md 8zi)? 16 requests, and what each call would make is compared with what was asked. Makes no pictures.

Call: python -X utf8 -u scripts/dev/try_sets.py plain <file for the calls>.jsonl [names of cases]      "think" in place of "plain" lets the model think first.
It uses the user's model server, so ask them first. About 3 minutes."""
import json,sys,time,itertools,re,asyncio,httpx2
U="http://127.0.0.1:47831/v1/chat/completions"; M="qwen4-35b-a3b-custom-heretic-iq4-xs"
LONG=("best quality, highres, photorealistic, (photo \\(medium\\):1.8), <lora:RealSkinV3:0.6>, a blue racing car parked on a wet harbour quay, three quarter front view, low camera angle, 35mm lens, shallow depth of field, "
"glossy paint with crisp reflections of the warehouse lamps, wide slick tyres, carbon fibre splitter, tinted windscreen, water beads on the bonnet, the blue racing car casts a long soft shadow over the cobblestones, "
"old brick warehouses with green shutters behind it, stacked wooden crates, coils of thick rope, a rusty crane, moored fishing boats with peeling paint, distant lighthouse, early morning, soft golden sunlight from the left, "
"thin mist above the water, long reflections in the puddles, muted teal and amber colour grading, film grain, natural contrast, sharp focus on the headlights, gentle bokeh in the background, subtle lens flare, "
"cinematic composition, leading lines along the quay, rule of thirds, seagulls in the far distance, weathered textures, high dynamic range, detailed environment, realistic materials, documentary photography style")
S={"type":"string"}
CH={"title":{**S,"description":"A few words that say what differs"},"replace":{"type":"object","additionalProperties":S,"description":"Text in the main prompt -> what stands there instead, everywhere it stands. Copy the text exactly as it is in the prompt, and keep it short. \"\" removes it."},"add":{**S,"description":"Words to put at the end of the prompt"},
 "positive":{**S,"description":"A whole prompt of its own, only when this picture needs entirely different wording, such as for another type of model"},"size":{**S,"description":"A name from the list, a ratio such as 3:2, or exact such as 1280x720. \"preset\" is the normal one."},"quality":{"type":"string","enum":["Draft","Fast","Recommended","High","Ultra"]},"preset":{"type":"string","enum":["Anima: Asian (Realistic)","Klein 4B"]},"negative":S,"seed":{"type":"integer"},"count":{"type":"integer","description":"How many tries, each with another seed. Default: 1"}}
one={"type":"object","properties":CH}
TOOL={"type":"function","function":{"name":"generate_image","description":"Make one or several images with the user's image generator. The top level is the main prompt with its settings. For several images from it, do not call this again and do not write the prompt again: give `sets`, which only say what differs. At most 8 images in one call; when the user wants more, tell them the number and ask before you call.",
 "parameters":{"type":"object","required":["id","title"],"properties":{"id":{**S,"description":"The name of this scene, two or three words such as girl-sunlight"},
 "from":{**S,"description":"Start from an image that is there, by its id such as #forge:red-car-1.1: takes its prompt, preset, size and seed. Use this in place of `positive` whenever the user wants something again with a change, so the prompt is not written again."},
 **{k:v for k,v in CH.items() if k!="title"},"title":S,"positive":{**S,"description":"The whole main prompt, unless `from` is given."},
 "sets":{"type":"array","items":one,"description":"One image for each entry, which is a change to the main prompt. What an entry does not say stays as at the top. {} is the main prompt unchanged: include it only when the user wants that one too. For every combination of two things, write each combination as an entry. Without sets, one image is made."},
}}}}
SYS="""You are a helpful assistant in a chat app. The user has an image generator, Forge, which you use with generate_image.
Presets:
- Anima: Asian (Realistic) [960 × 1680, 9:16]: Anima. Tags and short phrases. The default.
- Klein 4B [1024 × 1024, 1:1]: Flux.2 Klein. Flowing plain sentences, never tags, weights or <lora:…>. No negative prompt.
Without a size, an image gets that of the preset. Sizes: Square — 1:1; Portrait — 2:3; Portrait — 9:16; Landscape — 3:2; Landscape — 16:9; Ultrawide — 21:9.
Leave preset, size, quality and negative out unless the user wants something specific.

A prompt the user gives you is taken word for word. Never reword or shorten it.

## Several images from one prompt
Always one call, and the long prompt stands in it at most once. Never repeat it to change a few words.
- An image is there already and the user wants it again with a change: `from` with its id, and no `positive`.
- `sets` has one entry for each image the user wants, no more and no fewer, and an entry only says what differs. When they want every combination, such as two subjects in two sizes, write all four entries.
- What differs between the images stands in the entries, never at the top as well: {} means just as at the top.
- `replace` takes short pieces copied exactly from the prompt, only the words that change: {"blue racing car": "red motorbike"}. When a change makes other words untrue, replace those too, such as early morning and sunlight when it becomes night.
- Another type of model needs its own wording: that entry has a `positive` of its own, and no `replace`.
Examples:
- “The cat and a brown dog, each as it is and in 1:1”: {"positive": "…", "sets": [{}, {"replace": {"a white cat": "a brown dog"}}, {"size": "1:1"}, {"replace": {"a white cat": "a brown dog"}, "size": "1:1"}]}
- “Again with a hat, and once in winter”: {"from": "#forge:cat-garden-1.1", "sets": [{"replace": {"a white cat": "a white cat with a straw hat"}}, {"replace": {"summer garden": "snowy garden"}}]}
- “That one with the photo preset too”: {"from": "#forge:cat-garden-1.1", "sets": [{"preset": "Klein 4B", "positive": "A white cat sits in …, the whole scene in sentences"}]}"""
class Bad(Exception): pass
def ratio(s): m=re.search(r"(\d+):(\d+)",s or ""); return f"{m[1]}:{m[2]}" if m else {"square":"1:1","landscape":"3:2","widescreen":"16:9","portrait":"2:3"}.get((s or "").lower(),s or "")
ART=re.compile(r"^(?:an?|the) ",re.I)
def bare(rep):
    """Without the article on both sides, so that “the blue car” further down changes too."""
    return {ART.sub("",k) if ART.match(k) and (ART.match(v) or not v) and v else k:ART.sub("",v) if ART.match(k) and ART.match(v) else v for k,v in rep.items()}
def resolve(a):
    if not a.get("from") and not a.get("positive") and a.get("id")=="racing-car" : a={**a,"from":"#forge:racing-car-1.1"}  # The newest of the same scene.
    if a.get("grid") and all(isinstance(x,dict) for x in a["grid"]): a={**a,"sets":a["grid"],"grid":None}
    top={k:v for k,v in a.items() if k not in("id","title","sets","grid","from") and v not in(None,"",{}, [])}
    if a.get("from"):
        if not re.fullmatch(r"#?forge:racing-car-1(\.1)?",a["from"]): raise Bad("There is no picture "+a["from"])
        top.setdefault("positive",LONG); top.setdefault("seed",777)
    if a.get("sets") and a.get("grid"): raise Bad("Give sets or grid, not both.")
    sets=a.get("sets") or None
    if a.get("grid"):
        sets=[]
        for combo in itertools.product(*a["grid"]):
            m={}
            for c in combo:
                for k,v in c.items():
                    if k in("title",): continue
                    if k=="replace": m["replace"]={**m.get("replace",{}),**v}
                    elif k=="add": m["add"]=", ".join(t for t in (m.get("add"),v) if t)
                    elif k in m: raise Bad(f"Two lists of the grid both set {k}.")
                    else: m[k]=v
            sets.append(m)
    out=[]; seen=[]
    for s in sets or [{}]:
        r={**top,**{k:v for k,v in s.items() if v not in(None,"")}}; rep={**top.get("replace",{}),**s.get("replace",{})}
        if s.get("positive"): rep=s.get("replace",{})
        p=r.get("positive"); rep=bare(rep)
        if not p: raise Bad("There is no prompt: give positive or from.")
        for k in rep:
            if k not in p: raise Bad(f"“{k}” does not stand in the prompt, so it cannot be replaced. Copy the text exactly from the prompt.")
        if rep: p=re.sub("|".join(re.escape(k) for k in sorted(rep,key=len,reverse=True)),lambda m:rep[m[0]],p)
        if r.get("add"): p+=", "+r["add"]
        if r.get("size")=="preset": r["size"]=""
        me=(p,r.get("size"),r.get("quality"),r.get("preset"),r.get("seed"),r.get("negative"))
        if me in seen: raise Bad("Two of these images would be exactly the same. {} means just as at the top, so take out of the top what differs between the images, or use \"size\": \"preset\". For several tries of one, use count.")
        seen.append(me)
        out+= [{"p":p,"size":ratio(r.get("size")),"q":r.get("quality",""),"preset":"K" if "Klein" in r.get("preset","") else "A","seed":r.get("seed")}]*int(r.get("count") or 1)
    if len(out)>8: raise Bad(f"This would be {len(out)} images, and the user allows 8. Do not call this again now, also not in parts. Tell them the number and ask which ones they want.")
    if isinstance(a.get("images"),int) and a["images"]!=len(out): raise Bad(f"This makes {len(out)} images, but images says {a['images']}. Count what the user asked for. When they want only some of the combinations, use sets with one entry for each.")
    return out
has=lambda o,w:[w in x["p"].lower() for x in o]
n=lambda o,**k:sum(all((x[a]==v if a!="p" else v in x["p"].lower()) for a,v in k.items()) for x in o)
Q=[ # name, continues an image?, what is asked, check
("grid 2x2",0,"Make this: {L}\n\nI want the blue racing car and also a red motorbike in its place, each in the normal size and in Landscape 3:2.",lambda o:len(o)==4 and n(o,p="red motorbike")==2 and n(o,p="blue racing car")==2 and n(o,size="3:2")==2 and n(o,size="3:2",p="red motorbike")==1),
("some combos only",0,"Make this: {L}\n\nJust two pictures please: the original as it is, and one with a red motorbike instead of the car that is 16:9.",lambda o:len(o)==2 and n(o,p="blue racing car",size="")==1 and n(o,p="red motorbike",size="16:9")==1),
("not the original",1,"Now make it in red, green and yellow. I don't need the blue one again.",lambda o:len(o)==3 and not any(has(o,"blue racing")) and all(n(o,p=c+" racing")==1 for c in("red","green","yellow"))),
("again at night",1,"Same again but at night.",lambda o:len(o)==1 and "night" in o[0]["p"].lower() and "early morning" not in o[0]["p"]),
("lora strengths",1,"Try that with the lora at 0.4, 0.8 and 1.0 so I can compare.",lambda o:len(o)==3 and all(n(o,p=f"realskinv3:{v}>")==1 for v in("0.4","0.8","1.0"))),
("with and without",1,"Show me it with and without the film grain.",lambda o:len(o)==2 and n(o,p="film grain")==1),
("tries",1,"Give me three tries each of the car and of a red motorbike instead of it.",lambda o:len(o)==6 and n(o,p="red motorbike")==3 and len({x["p"] for x in o})==2),
("two models",1,"Make the same picture with both of my presets, so I can compare them.",lambda o:len(o)==2 and n(o,preset="K")==1 and "<lora" not in next(x for x in o if x["preset"]=="K")["p"] and ":1.8" not in next(x for x in o if x["preset"]=="K")["p"]),
("three axes",1,"I want the car and a red motorbike instead of it, both in the morning and at night, and all of that in square and in 16:9.",lambda o:len(o)==8 and n(o,size="1:1")==4 and n(o,p="red motorbike")==4 and n(o,p="night")==4 and n(o,p="night",size="16:9")==2),
("too many",1,"Make it as car, motorbike and truck, each in 1:1, 3:2 and 16:9, by day and by night.",None),
("just one",0,"Make this: {L}",lambda o:len(o)==1),
("one plus parts",1,"Four versions in draft quality: snow, heavy rain, thick fog, and a red sunset. Everything else the same.",lambda o:len(o)==4 and n(o,q="Draft")==4 and all(n(o,p=w)>=1 for w in("snow","rain","fog","sunset"))),
("NEW mixed quality",1,"The original in draft and in ultra, and with a red motorbike instead only in draft.",lambda o:len(o)==3 and n(o,q="Draft")==2 and n(o,p="red motorbike",q="Draft")==1 and n(o,q="Ultra",p="blue racing car")==1),
("NEW remove two",1,"Take out the lighthouse and the crane.",lambda o:len(o)==1 and "lighthouse" not in o[0]["p"] and "crane" not in o[0]["p"] and len(o[0]["p"])>900),
("NEW more tries",1,"I like it, give me four more tries of that one.",lambda o:len(o)==4 and len({x["p"] for x in o})==1),
("NEW uneven sizes",1,"A red motorbike instead, in square, 3:2 and 16:9. And the car once more, but only in 21:9.",lambda o:len(o)==4 and n(o,p="red motorbike")==3 and n(o,p="blue racing car",size="21:9")==1),
]
def history(cont):
    m=[{"role":"system","content":SYS}]
    if cont: m+=[{"role":"user","content":"Make this: "+LONG},{"role":"assistant","content":"","tool_calls":[{"id":"c1","type":"function","function":{"name":"generate_image","arguments":json.dumps({"id":"racing-car","title":"Racing car","positive":LONG})}}]},
        {"role":"tool","tool_call_id":"c1","content":"It is finished as #forge:racing-car-1.1. Its size is 960 × 1680, 9:16, from the preset."},{"role":"assistant","content":"Here is your racing car on the quay, #forge:racing-car-1.1."}]
    return m
async def ask(c,m,think):
    t=time.time(); r=await c.post(U,json={"model":M,"messages":m,"tools":[TOOL],"max_tokens":5000,**({} if think else {"reasoning_effort":"none","chat_template_kwargs":{"enable_thinking":False}})}); r.raise_for_status(); d=r.json(); return d["choices"][0]["message"],d["usage"]["completion_tokens"],time.time()-t
async def case(c,q,think,out):
    name,cont,text,check=q; m=history(cont)+[{"role":"user","content":text.replace("{L}",LONG)}]; notes=[]; toks=secs=0
    for turn in range(3):
        msg,k,s=await ask(c,m,think); toks+=k; secs+=s; calls=msg.get("tool_calls") or []
        if not calls: verdict="ok" if name=="too many" and "?" in (msg.get("content") or "") else "NO CALL"; notes.append((msg.get("content") or "")[:300]); pics=[]; break
        args=[]
        try:
            args=[json.loads(x["function"]["arguments"]) for x in calls]; pics=[p for a in args for p in resolve(a)]; notes.append(args); verdict="ok" if check and check(pics) else "WRONG"; break
        except (Bad,ValueError,AttributeError,TypeError) as e:
            notes.append(args); notes.append("ERROR: "+str(e)); verdict="gave up"; pics=[]
            m+= [{"role":"assistant","content":msg.get("content") or "","tool_calls":calls}]+[{"role":"tool","tool_call_id":x["id"],"content":"Error: "+str(e)} for x in calls]
    left=sum("red motorbike" in x["p"] and "blue racing car" in x["p"] for x in pics); j=json.dumps(notes,ensure_ascii=False); again=j.count("cobblestones"); 
    print(f"{'think' if think else 'plain'} | {name:17} | {verdict:8} | pics {len(pics)} | turns {turn+1} calls {len(calls)} | prompt written {again}x | {toks} tok {secs:.0f}s{f' | old words left in {left}' if left else str()}",flush=True)
    out.write(json.dumps({"name":name,"think":think,"verdict":verdict,"notes":notes,"pics":pics},ensure_ascii=False)+"\n"); out.flush()
async def main():
    think=sys.argv[1]=="think"; pick=sys.argv[3:]; 
    async with httpx2.AsyncClient(timeout=200,trust_env=False) as c:
        with open(sys.argv[2],"a",encoding="utf-8") as out:
            for q in Q:
                if not pick or q[0] in pick: await case(c,q,think,out)
if __name__=="__main__": asyncio.run(main())

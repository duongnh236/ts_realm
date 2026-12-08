# Usage: python3 make_skilldb.py <path/to/Skill_C.dat> <out tsr_skilldb.lua> [skill_icons_dir]
import struct,sys,os
class R:
    def __init__(s,d):s.d=d;s.p=0
    def r(s,f):v=struct.unpack_from('<'+f,s.d,s.p)[0];s.p+=struct.calcsize(f);return v
    def s(s):n=s.r('H');t=s.d[s.p:s.p+n].decode('utf-16le','replace');s.p+=n;return t.strip()
r=R(open(sys.argv[1],'rb').read());sk={}
for _ in range(r.r('i')):
    d=dict(name=r.s(),kind=r.r('B'),id=r.r('H'),sp=r.r('H'),elem=r.r('B'),num=r.r('I'),attr=r.r('B'),level=r.r('B'),way=r.r('B'),area=r.r('B'),
      round=r.r('B'),sec=r.r('B'),hit=r.r('B'),times=r.r('B'),limitLv=r.r('B'),lp=r.r('B'),lup=r.r('B'),maxLv=r.r('B'),pre=r.r('H'),atkKind=r.r('H'),turn=r.r('B'),pre2=r.r('H'),learnLimit=r.r('B'),useLimit=r.r('H'),grow=r.r('H'),desc=r.s())
    sk[d['id']]=d
icons=set()
if len(sys.argv)>3: icons=set(int(f[:-4]) for f in os.listdir(sys.argv[3]) if f.endswith('.png') and f[:-4].isdigit())
AREA_N={0:1,1:1,2:2,3:3,4:3,5:5,6:6,7:5,8:10,20:10,255:10}
HARD={1,2,3,5,6,7};SOFT={171,172,173,174,175,176,177,179,180,181,183,187,188,240}
BUFFH={51,52,53,54,55,56,57,58,101,102,103,104,105,106,107,108,109,110,111,112,113,114,115,170,241,242}
SHIELD_HITS={56,57,101,103,104,110,111,112,113,114,115,242,102,105}
NONCOMBAT={14003,14004,14005,14009,14010,14011,14016,14017,14018,14019,14020,14023,14026,14027,14028,14032,14034,10020,11020,12020,13019,14035,14038,14039,14041,14043,14045,14047,14048,14049,14050,14051,14052,14025,14077,14001}
def kw(d,*ws): return any(w in d for w in ws)
out={}
for i,v in sk.items():
    w=v['way'];h=v['hit'];d=(v['desc']or'').lower();nm=v['name'];cat=[]
    if i in NONCOMBAT or v['kind'] in (6,9,10) or i in (17001,19001,20002,20003,20001,20004,20005,20008,20007) or (w==0 and h==0 and i<30000): cat=['x']
    elif 'bị động' in d or 'bị động' in nm.lower() or (w==0 and h==243) or v['kind']==16 and w==0: cat=['x']
    else:
        if w==3 or h in HARD: cat.append('hcc')
        if h in (173,174): cat.append('scc')
        elif h in SOFT: cat.append('debuf')
        if w in (5,18): cat.append('cleanse')
        if w==16: cat.append('dispel')
        if w in (7,14): cat.append('heal')
        if w==8 and i==11013: cat.append('revive')
        if w==6: cat.append('sprec')
        if w==21: cat.append('taunt')
        if w==17 and i==20006: cat.append('guard')
        if w in (4,19) or h in BUFFH:
            if h in SHIELD_HITS or kw(d,'giảm st','phòng ngự','khiên','chống đỡ','miễn'): cat.append('shield')
            elif h and h<170 or w in (4,19): cat.append('buff')
        if w==9: cat.append('buff')
        if h==243 or not cat:
            if kw(d,'hồi máu','trị liệu','hồi phục hp','chữa','trị thương') and 'heal' not in cat: cat.append('heal')
            if kw(d,'hồi sinh','sống lại') and 'revive' not in cat: cat.append('revive')
            if kw(d,'giải trừ','hóa giải','thanh tẩy','xóa bỏ') and 'cleanse' not in cat: cat.append('cleanse')
            if kw(d,'choáng','hôn mê','đóng băng','băng phong','trói','tê liệt','không thể hành động') and 'hcc' not in cat: cat.append('hcc')
            if kw(d,'hỗn loạn','mị hoặc') and 'scc' not in cat: cat.append('scc')
            if kw(d,'giảm st nhận','khiên','miễn nhiễm','chống đỡ') and 'shield' not in cat: cat.append('shield')
        if w in (1,2,15,20,22) or (v['atkKind'] and w not in (4,5,6,7,8,14,16,17,18,19,21)) or (h==243 and kw(d,'sát thương','tấn công','st ','chém','gây')):
            if w!=15 or kw(d,'tấn công','sát thương'):
                if 'atk' not in cat: cat.append('atk')
    out[i]=dict(c=cat,n=AREA_N.get(v['area'],1))
# manual overrides
def setc(i,c):
    if i in out: out[i]['c']=c
setc(14056,['shield']);setc(22044,['shield','buff']);setc(11016,['cleanse','heal']);setc(13040,['debuf']);setc(12052,['atk'])
setc(14002,['x']);setc(18001,['x']);setc(20046,['dispel'])
out[11010]['n']=10;out[11009]['n']=10
CLEANSE={11015:[1],14007:[6],14022:[173,174],14014:[171]}
L=['-- AUTO-GENERATED from Skill_C.dat (TS Legend vi-2.4.69) by make_skilldb.py. Do not edit by hand.','TSR_SKILLDB = {']
for i in sorted(out):
    fl=[c for c in out[i]['c'] if c!='x']
    if not fl: continue
    v=sk[i]
    parts=[f'sp={v["sp"]}',f'el={v["elem"]}',f'a={v["area"]}',f'n={out[i]["n"]}',f'h={v["hit"]}',f'r={v["round"]}',f'w={v["way"]}']+[f'{f}=true' for f in fl]
    if 'hcc' in fl and v['round']==0 and v['hit'] in HARD and i not in (22044,): parts.append('chance=true')
    if i in CLEANSE: parts.append('cl={'+','.join(map(str,CLEANSE[i]))+'}')
    elif 'cleanse' in fl: parts.append('clall=true')
    if v['atkKind']: parts.append(f'phys={v["atkKind"]}')
    if i in icons: parts.append('icon=true')
    L.append(f'  [{i}]={{{",".join(parts)},name="'+v['name'].replace('"','\\"')+'"},')
L.append('}')
open(sys.argv[2],'w').write('\n'.join(L)+'\n');print(len(L)-3,'skills')

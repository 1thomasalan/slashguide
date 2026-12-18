# sitegen_calm/make_answers.py: builds calm_answers.json for the live Calm build (from calm-v2 build_data.py, 2026-12-18).
# Builds data.json for the Calm v2 mock (copied from Calm, 2026-12-18): adds short titles (DRAFT) and paste-box slot matching.
# Builds data.json for the Calm mock. Prompt fields come from final_prompts.json.
# Answer excerpts are verbatim lines (markdown ** * # stripped) from real Claude test files whose PROMPT equals the prompt's example.
import json,re,os
W='/workspace/projects/6d028cca-4102-4813-b7c7-d209fbf8d741/work/'
R=W+'research/'
PL=json.load(open(R+'final_prompts.json'))
combo={t['cmd']:t for t in json.load(open(W+'epic/combo/data.json'))['tasks']}
DASH=re.compile('[\u2014\u2013]')
GUARDS=['[blank]','[need: what]']
def load_out(cmd):
    for f in (R+f'tests_final/{cmd}_claude.txt',R+f'tests_claude/{cmd}.txt'):
        if os.path.exists(f):
            t=open(f).read()
            pr=t.split('PROMPT:',1)[1].split('--- OUTPUT ---')[0].strip()
            return f, pr, t.split('--- OUTPUT ---',1)[1]
    return None,None,None
def clean(l):
    l=l.replace('**','').replace('__','')
    l=re.sub(r'^#+\s*','',l)
    l=re.sub(r'(?<![\w\[])\*(?!\s)([^*]+)\*','\\1',l)
    l=re.sub(r'^\s*[\*\-]\s+','- ',l)
    return l.rstrip()
def excerpt(out):
    lines=[clean(l) for l in out.strip().split('\n')]
    res=[];n=0;skipped=False
    for l in lines:
        if not l.strip():
            if res and res[-1]!='': res.append('')
            continue
        if l.strip()=='---' or l.strip().startswith('|') or DASH.search(l) or '`' in l:
            skipped=True; continue
        if skipped and res and res[-1] not in ('…',''): res.append('…')
        skipped=False
        if n+len(l)>820 and res: res.append('…'); break
        res.append(l); n+=len(l)
    while res and res[-1]=='': res.pop()
    # make sure a kept blank shows if the answer has any
    ex='\n'.join(res)
    if not re.search(r'\[[^\]]+\]',ex):
        for l in lines:
            if re.search(r'\[[^\]]+\]',l) and not DASH.search(l) and not l.strip().startswith('|') and len(l)<300:
                if res[-1]!='…': res.append('…')
                res.append(l); break
    return res
def guard_sentence(prompt):
    sents=re.split(r'(?<=[.!?])\s+',prompt)
    for i,s in enumerate(sents):
        if '[blank]' in s or '[need:' in s:
            if i and re.search(r'only the facts',sents[i-1],re.I): return sents[i-1]+' '+s
            return s
    for s in sents:
        if re.search(r'only the facts|Do not (invent|make up|guess)|Don\'t (invent|make up|guess)',s,re.I): return s
    return None
def slots(prompt,example):
    parts=re.split(r'(\[[^\]]+\])',prompt);rx='';sl=[];prev_inline_paste=False
    for s in parts:
        if re.fullmatch(r'\[[^\]]+\]',s) and s not in GUARDS and not s.startswith('[need:'):
            inline_paste=s.lower().startswith('[paste') and not rx.endswith(re.escape('\n')) and not rx.endswith('\n')
            rx+=('"?(.+?)"?' if inline_paste else '(.+?)');sl.append(s);prev_inline_paste=inline_paste
        else:
            if prev_inline_paste and s.startswith('.'): rx+=r'\.?'+re.escape(s[1:])
            else: rx+=re.escape(s)
            prev_inline_paste=False
    m=re.fullmatch(rx,example,re.S)
    return [v for v in m.groups()] if m else None
TITLES={ # DRAFT short page titles, hand-written 2026-12-18
 'proofread':'Fix spelling and grammar','shorter':'Make it shorter','tone':'Check how it sounds',
 'warmer':'Make it sound friendlier','formal':'Make it sound professional','bluf':'Put the main point first',
 'plainlanguage':'Rewrite it in plain words','explain':'Explain it simply','eli5':"Explain it like I'm five",
 'jargon':'Turn jargon into plain English','quizme':'Quiz me on it','define':'What does this word mean?',
 'stepbystep':'Walk me through it, one step at a time','techhelp':'Fix a tech problem',
 'fixit':'Fix something at home','settings':'Find a setting on my device'}
items=[];stat={'ans':0,'guard':0,'ex':0}
for p in PL:
    cmd=p['cmd'];it=dict(cmd=cmd,edition=p['edition'],section=p['section'],does=p['does'],prompt=p['prompt'],check=p['check'],example=p['example'])
    if cmd in TITLES: it['title']=TITLES[cmd]
    g=guard_sentence(p['prompt'])
    if g: it['guard']=g
    exv=slots(p['prompt'],p['example'])
    if exv: it['exv']=exv; stat['ex']+=1
    f,pr,out=load_out(cmd)
    if out and pr==p['example'].strip():
        if cmd in combo and combo[cmd]['lines']:
            lines=combo[cmd]['lines']
        else:
            lines=excerpt(out)
        plain=out.replace('**','').replace('*','')
        for l in lines:
            assert l in ('…','') or clean(l) in '\n'.join(clean(x) for x in out.split('\n')) or l in plain,(cmd,l)
        it['answer']=lines; it['src']=f.replace(W,'work/'); stat['ans']+=1
        it['kept']=len(re.findall(r'\[[^\]]+\]',' '.join(lines)))
        if g and it['kept']: stat['guard']+=1
    for k in ('does','prompt','check'):
        assert not DASH.search(it[k]),(cmd,k)
    if 'answer' in it: assert not DASH.search(' '.join(it['answer'])),cmd
    items.append(it)
json.dump(items,open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'calm_answers.json'),'w'),ensure_ascii=False)
print(len(items),stat)

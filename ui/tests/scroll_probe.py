"""Test-only instrumentation. Operate on disposable source copies before a Vite build."""
import base64
import json
import math
import re
from pathlib import Path

NAMES = ("itemHint", "resizeCards", "measure", "onScroll", "date")
def instrument(src):
    for file, names in [('App.vue', ('itemHint','resizeCards','onScroll')), ('cardLayout.ts', ('measure',))]:
        path = src / file
        text = path.read_text(encoding='utf-8')
        for name in names:
            match, = re.finditer(r'^( *)function '+name+r'\(.*?\) \{\n', text, re.M)
            end = text.index('\n'+match[1]+'}', match.end())
            text = (text[:match.end()] + 'const stats=(window as any).__scroll; const started=performance.now(); try {\n'
                    + text[match.end():end] + '\n} finally { stats.' + name + '++; stats.' + name +
                    'Ms += performance.now() - started; }' + text[end:])
        if file == 'App.vue':
            code, = re.findall(r'`记录于 \$\{(.*)\}`', text)
            line = '    `记录于 ${'+code+'}`,'
            assert '  return [\n'+line in text
            text = text.replace('  return [\n'+line, '  const formatted = '+code+
                                '; stats.dateMs += performance.now()-started; stats.date++;\n  return [\n    `记录于 ${formatted}`,')
            settings = 'const page = ref<'
            assert text.count(settings)==1
            text = text.replace(settings, """const probe = (window as any).__scroll = { reads: [] as number[][] };
const listClips = api.listClips;
api.listClips = async (...args) => {
  const t = performance.now();
  const result = await listClips(...args);
  probe.reads.push([args[3], args[4], result[0]?.id, performance.now()-t]);
  return result;
};
""" + settings)
        else:
            line='const height = card.getBoundingClientRect().height;'
            assert text.count(line)==1
            text = text.replace(line, 'stats.rect++; '+line)
        path.write_text(text, encoding='utf-8')

RESET = {n+s:0 for n in NAMES for s in ('','Ms')} | {'rect':0,'reads':[]}
SCROLL = """({duration,reset}) => new Promise(resolve=>{
  const list=document.querySelector('.list');
  const stamp=[], actual=[];
  let start;
  function tick(ts){
    if (!stamp.length) {
      start=ts;
      Object.assign(window.__scroll,reset);
      performance.mark('scrollBeginQA');
    }
    stamp.push(ts);
    actual.push(performance.now());
    const progress = Math.min(1,(ts-start)/duration);
    list.scrollTop=Math.round(30000*(1-Math.abs(2*progress-1)));
    if (progress<1) requestAnimationFrame(tick);
    else requestAnimationFrame(()=>requestAnimationFrame(()=>{
      performance.mark('scrollEndQA');
      resolve({...window.__scroll,stamp,actual,top:list.scrollTop,first:document.querySelector('.item').dataset.id,
        mounted:list.querySelectorAll('.item').length,focused:document.activeElement===document.querySelector('.search input')});
    }));
  }
  requestAnimationFrame(tick);
})"""

def pct(samples,p):
    return sorted(samples)[math.ceil(len(samples)*p/100)-1]

def trace_metrics(events):
    marks = [e for e in events if e['name'] in ('scrollBeginQA','scrollEndQA')]
    start,end = marks
    assert start['name']=='scrollBeginQA' and end['name']=='scrollEndQA'
    out={}
    for name in ('Paint','Layout','UpdateLayoutTree','PrePaint'):
        times = [e['dur'] for e in events if e['name']==name and e['ph']=='X'
                 and e['pid']==start['pid'] and e['tid']==start['tid'] and start['ts']<=e['ts']<end['ts']]
        out[name] = [len(times),sum(times)/1000]
    assert out['Paint'][0],out
    return out

def sample(page,material,duration=10000):
    page.wait_for_selector('.shell.standard .item')
    page.wait_for_function('m=>document.documentElement.dataset.material===m',arg=material)
    page.wait_for_timeout(350)
    env=page.evaluate("""()=>({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,
       ua:navigator.userAgent,locale:navigator.language,material:document.documentElement.dataset.material,
       fill:getComputedStyle(document.querySelector('.shell')).backgroundColor,
       first:document.querySelector('.item').dataset.id,zone:new Intl.DateTimeFormat().resolvedOptions().timeZone})""")
    assert (env['width'],env['height'],env['dpr'])==(400,600,1),env
    page.mouse.move(1,1)
    session=page.context.new_cdp_session(page)
    session.send('Tracing.start',{'categories':'devtools.timeline,blink.user_timing','transferMode':'ReturnAsStream'})
    stats=page.evaluate(SCROLL,{'duration':duration,'reset':RESET})
    done=[]
    session.on('Tracing.tracingComplete',lambda x: done.append(x))
    session.send('Tracing.end')
    for _ in range(200):
        if done: break
        page.wait_for_timeout(50)
    stream=done[0]['stream']
    parts=[]
    while True:
        chunk=session.send('IO.read',{'handle':stream, 'size':1048576})
        parts.append(base64.b64decode(chunk['data']).decode() if chunk.get('base64Encoded') else chunk['data'])
        if chunk['eof']: break
    session.send('IO.close',{'handle':stream})
    session.detach()
    stats.update(trace_metrics(json.loads(''.join(parts))['traceEvents']))
    gaps=[b-a for a,b in zip(stats['stamp'],stats['stamp'][1:])]
    stats.update(frames=len(gaps),p50=pct(gaps,50),p95=pct(gaps,95),p99=pct(gaps,99),
                 over50=sum(x>50 for x in gaps),maxGap=max(gaps),env=env)
    assert stats['first']==env['first'] and stats['top']==0 and stats['mounted']<24 and stats['measure']>0,stats['first']
    return stats

def brief(s):
    return {k:round(v,3) if isinstance(v,float) else v for k,v in s.items() if k not in ('stamp','actual','env','reads')} | {'pages':len(s['reads'])}

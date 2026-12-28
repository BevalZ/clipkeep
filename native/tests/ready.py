from playwright.sync_api import sync_playwright
import time

def observe():
    pw=sync_playwright().start()
    browser=pw.chromium.connect_over_cdp('http://127.0.0.1:9225')
    pages=[page for context in browser.contexts for page in context.pages]
    print('Release windows:',[p.url for p in pages],flush=True)
    page=next(p for p in pages if 'tauri.localhost' in p.url and 'tray' not in p.url)
    page.evaluate("""() => {
        window.testKeys=[];
        window.addEventListener('keydown', e=>window.testKeys.push([e.key,e.target.tagName,e.defaultPrevented]));
    }""")
    return page

def diagnose(page,stage):
    print('WebView',stage,page.evaluate("""() => ({
        focus:document.hasFocus(), active:document.activeElement?.tagName, visibility:document.visibilityState,
        selected:document.querySelector('.item.selected')?.dataset.id, count:document.querySelectorAll('.item').length,
        panel:document.querySelector('.preview-panel')?.getAttribute('aria-label'), keys:window.testKeys.slice(-14),
        alerts:[...document.querySelectorAll('[role="alert"],.notice-banner,.preview-error')].map(el=>el.innerText.slice(0,75))
    })"""),flush=True)

def wait_card(page,kind):
    start=time.monotonic()
    try:
        page.wait_for_function("""kind => {
          const card=document.querySelector('.item.selected')
          return card && card.offsetHeight && (kind==='image' ? !!card.querySelector('.image-summary') :
                 card.innerText.includes('修复版EXE验收')) && document.activeElement===document.querySelector('.search input') && document.hasFocus()
        }""",arg=kind,timeout=12000)
    finally:
        diagnose(page,'Waited for '+kind+' '+str(round(time.monotonic()-start,3))+' s')

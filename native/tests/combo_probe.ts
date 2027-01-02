import { invoke } from "@tauri-apps/api/core";
import { once } from "@tauri-apps/api/event";
const get = (s:string) => document.querySelector<HTMLElement>(s);
const pause = (n:number) => new Promise<void>(resolve=>setTimeout(resolve,n));
async function wait(test:()=>unknown, name: string) {
  for (let i=0; i<260; i++) {
    if(test()) return;
    await pause(25);
  }
  throw Error("Timed out: " + name + " " + document.body.innerText.slice(0,300));
}
async function run() {
  for (const mode of ["tab","space","none","cancel","reset"]) {
    await wait(()=>get(".combo-trigger") && document.hasFocus() && get(".item"),"open "+mode);
    await pause(240);
    let show!:()=>void;
    const next = new Promise<void>(resolve=>{show=resolve;});
    await once("window-shown",()=>show());
    let hidden = false;
    await once("window-hidden",()=>{hidden=true;});
    if (mode === "reset") {
      await invoke("hide_window");
    } else {
      get(".combo-trigger")!.click();
      await wait(()=>get(".find input"),"search");
      for(const word of ["QA-gamma","QA-alpha","QA-beta"]) {
        const input = get(".find input") as HTMLInputElement;
        input.value = word;
        input.dispatchEvent(new Event("input",{bubbles:true}));
        await wait(()=>document.querySelectorAll(".candidate").length===1 && get(".candidate")?.innerText.includes(word),word);
        get(".candidate")!.click();
      }
      await pause(60);
      for(let i=0;i<2;i++) {
        get('[aria-label="下移第 '+(i+1)+' 条"]')!.click();
        await pause(60);
      }
      if (Array.from(document.querySelectorAll(".combo ol .name")).map(el=>el.textContent).join()!=="QA-alpha,QA-beta,QA-gamma") throw Error("wrong order");
      const key=get(".combo select") as HTMLSelectElement;
      key.value=mode==="cancel"?"tab":mode;
      key.dispatchEvent(new Event("change",{bubbles:true}));
      get(".combo .confirm")!.click();
    }
    await wait(()=>hidden,"hide "+mode);
    await invoke("p4_report",{stage:"ready",result:mode});
    await next;
  }
}
if(!location.search.includes("tray")) void run().catch(error=>invoke("p4_report",{stage:"failed",result:String(error)}));

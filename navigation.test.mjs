import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('./index.html',import.meta.url),'utf8').split('<script>').at(-1).split('</script>')[0];
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function boot(path){
 const location=new URL(path,'http://localhost:5194'),events={},stack=[],nodes={};
 const node=()=>({querySelectorAll:()=>[],querySelector:()=>null,classList:{toggle(){}},append(){},addEventListener(){}});
 const c={URLSearchParams,URL,location,crypto,console,localStorage:{getItem(){},setItem(){}},document:{body:node(),getElementById:id=>nodes[id]??=node(),createElement:node,querySelectorAll:()=>[]},
 history:{pushState(a,b,u){location.href=new URL(u,location).href;stack.push(location.hash)},replaceState(a,b,u){location.href=new URL(u,location).href}},
 addEventListener:(k,fn)=>events[k]=fn,scrollTo(){},icon:()=>'',DESK_PAGES:new Set(),deskStopPoll(){},deskState:{},fetch:async()=>({ok:true,json:async()=>({content:[],leaderUsage:[],usage:[],item:{title:'demo'}})})};
 c.window=c;vm.createContext(c);vm.runInContext(code,c);
 return {c,location,events,stack,page:()=>vm.runInContext('page',c)};
}
test('navigation, refresh and history',async()=>{
 const {c,location,events,stack,page}=boot('/#/cho-duyet');await tick();
 assert.equal(page(),'Kiểm duyệt');
 c.go('Leader');assert.equal(location.hash,'#/chat');
 const count=stack.length;c.go('Leader');assert.equal(stack.length,count);
 location.hash='#/ke-hoach-tuan';(events.popstate||events.hashchange)({});await tick();assert.equal(page(),'Kế hoạch');
 const fresh=boot(location.href);await tick();assert.equal(fresh.page(),'Kế hoạch');
});

test('article deep link, OAuth and invalid routes',async()=>{
 const a=boot('/#/bai-viet/a%20b'), b=boot('/?tab=social&oauth=ok'), d=boot('/#/constructor');
 await tick();
 assert.equal(a.page(),'Bài viết');assert.equal(vm.runInContext('selected',a.c),'a b');
 assert.equal(b.location.hash,'#/ket-noi-fb');assert.equal(d.location.hash,'#/tong-quan');
 for(const page of vm.runInContext('pages',a.c)){
   const h=a.c.routeHash(page);assert.equal(a.c.parseRoute(h).page,page);
 }
});

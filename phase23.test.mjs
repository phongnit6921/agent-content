process.env.TOMEC_TEXT_ENGINE='hermes';
import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {mkdtempSync,mkdirSync,copyFileSync,cpSync,writeFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {backup,DatabaseSync} from 'node:sqlite';
import {setImmediate as tick} from 'node:timers/promises';
import {crew,model as defaultCrewModel} from './crew.mjs';

test('CLI mặc định là Gemini, không silent Codex',()=>{
 assert.match(defaultCrewModel,/gemini/i);
 assert.doesNotMatch(defaultCrewModel,/codex/i);
});

test('Phase 2.3 API contract: 2 đường delegation, approve/reject/feedback/accept, guard retry/race, GA4/GSC evidence, không ghi đè bài gốc',async()=>{
 const root=mkdtempSync(join(tmpdir(),'phase23-'));
 const dest=join(root,'data/snapshot');
 mkdirSync(dest,{recursive:true});
 for(const f of ['server.mjs','crew.mjs'])copyFileSync(f,join(root,f));
 copyFileSync('data/snapshot/manifest.json',join(dest,'manifest.json'));
 cpSync('data/snapshot/assets',join(dest,'assets'),{recursive:true});
 const src=new DatabaseSync('data/snapshot/tomec.db',{readOnly:true});
 await backup(src,join(dest,'tomec.db'));
 src.close();

 const analyticsFixture={
  fetchedAt:'2026-12-20T08:00:00.000Z',
  days:28,
  source:'direct',
  ga4:{startDate:'2026-11-22',endDate:'2026-12-20',totals:{sessions:1234,totalUsers:987},pages:[{path:'/UNUSED_RAW_CACHE_SENTINEL'}]},
  gsc:null,
 };
 writeFileSync(join(root,'data/analytics-cache.json'),JSON.stringify(analyticsFixture));

 const seenPrompts=[];
 const mockSeq=[
  {research:true,write:true,brief:'SEO 1 bài'},
  'Gợi ý từ khóa từ dữ liệu GA4',
  'Bản nháp v1 có số liệu',
  {pass:false,issues:['Thiếu nguồn GSC'],unverified:true,note:'Chưa đạt QC 1'},
  {pass:true,issues:[],unverified:false,note:'Cần bổ sung GSC'},
  {research:true,write:true,brief:'SEO 1 bài v2'},
  'Gợi ý từ khóa v2',
  'Bản nháp v2 hoàn chỉnh',
  {pass:true,issues:[],unverified:false,note:'Đạt QC 1'},
  {pass:true,issues:[],unverified:false,note:'Đạt QC 2'},
 ];
 let leaderMode='chat';
 const mock=http.createServer(async(req,res)=>{
  let body='';for await(const c of req)body+=c;
  const parsed=JSON.parse(body||'{}');
  const promptText=JSON.stringify(parsed.messages||[]);
  seenPrompts.push(promptText);
  if(leaderMode==='delegate_tag'){
   res.end(JSON.stringify({model:'mock-leader',choices:[{message:{content:'Em lập kế hoạch chờ duyệt. [[DELEGATE: Viết bài tối ưu SEO]]'}}],usage:{prompt_tokens:10,completion_tokens:8,total_tokens:18}}));
   return;
  }
  const next=mockSeq.shift();
  const content=typeof next==='string'?next:JSON.stringify(next||{pass:true,issues:[],unverified:false,note:'OK'});
  res.end(JSON.stringify({model:'mock-gemini',choices:[{message:{content}}],usage:{prompt_tokens:5,completion_tokens:5,total_tokens:10}}));
 });
 await new Promise(r=>mock.listen(0,'127.0.0.1',r));
 process.env.HERMES_URL='http://127.0.0.1:'+mock.address().port;
 process.env.HERMES_KEY='fake';
 delete process.env.TOMEC_DB;

 let app;
 async function start(){
  app=await import(pathToFileURL(join(root,'server.mjs')).href+'?'+Math.random());
  await new Promise(r=>app.server.listen(0,'127.0.0.1',r));
 }
 async function stop(){
  if(app?.server?.listening)await new Promise(r=>app.server.close(r));
  app?.closeLocal();
 }
 async function req(method,path,body,expectedStatus=200){
  const r=await fetch('http://127.0.0.1:'+app.server.address().port+path,{
   method,
   headers:{'Content-Type':'application/json'},
   body:body===undefined?undefined:JSON.stringify(body),
  });
  const data=await r.json();
  assert.equal(r.status,expectedStatus,data.error||JSON.stringify(data));
  return data;
 }

 try{
  await start();
  const dashInit=app.dashboard();
  assert.equal(dashInit.approvalFlow,true);
  const actualPort=app.server.address().port;
  const sameOrigin=await fetch(`http://127.0.0.1:${actualPort}/api/jobs`,{headers:{Origin:`http://127.0.0.1:${actualPort}`}});
  assert.equal(sameOrigin.status,200);
  const evilOrigin=await fetch(`http://127.0.0.1:${actualPort}/api/jobs`,{headers:{Origin:'http://evil.example'}});
  assert.equal(evilOrigin.status,403);
  if(actualPort!==5194){
   const wrongPort=await fetch(`http://127.0.0.1:${actualPort}/api/jobs`,{headers:{Origin:'http://127.0.0.1:5194'}});
   assert.equal(wrongPort.status,403);
  }
  const item=dashInit.content[0];
  const originalBody=app.context(item.id).item.body;

  // 1) Chat delegation route: delegate:true
  const d1=await req('POST','/api/chat',{session:'s-p23-1',message:'Viết bài tối ưu SEO cho bài này',contentId:item.id,delegate:true});
  assert.equal(typeof d1.answer,'string');
  assert.ok(d1.details&&typeof d1.details==='object');
  assert.ok(d1.jobId);
  assert.equal(seenPrompts.length,0);

  // 2) Chat delegation route: [[DELEGATE: ...]] tag (autoDelegated)
  leaderMode='delegate_tag';
  const d2=await req('POST','/api/chat',{session:'s-p23-2',message:'Nhờ team xử lý bài này',contentId:item.id});
  assert.equal(typeof d2.answer,'string');
  assert.match(d2.answer,/chờ duyệt/i);
  assert.match(d2.answer,/chưa chạy/i);
  assert.equal(d2.details.autoDelegated,true);
  assert.ok(d2.jobId);
  assert.equal(seenPrompts.length,1); // only leader chat call, NO worker call!
  leaderMode='chat';

  // 3) GET /api/jobs array & schema
  const jobs=await req('GET','/api/jobs');
  assert.ok(Array.isArray(jobs));
  const j1=jobs.find(j=>j.id===d1.jobId);
  assert.ok(j1);
  assert.equal(j1.status,'pending_approval');
  assert.equal(j1.session,'s-p23-1');
  assert.equal(j1.contentId,item.id);
  assert.equal(j1.version,1);
  assert.equal(j1.feedback,'');
  assert.deepEqual(j1.versions,[]);
  assert.ok(Array.isArray(j1.steps));
  assert.ok(j1.plan&&typeof j1.plan.summary==='string'&&Array.isArray(j1.plan.steps)&&typeof j1.plan.estimate==='number'&&Array.isArray(j1.plan.sources)&&typeof j1.plan.model==='string');
  assert.notEqual(j1.plan.model,'deterministic');
  assert.ok(j1.plan.models&&typeof j1.plan.models==='object');
  assert.ok(j1.plan.sources.some(s=>s.includes('GA4')&&s.includes('toàn site')&&s.includes('2026-12-20')&&s.includes('1234')));
  assert.ok(j1.plan.sources.some(s=>s.includes('GSC')&&s.includes('toàn site')&&/THIẾU/i.test(s)));

  // 4) Guard retry/accept/feedback/stale approve before running
  await req('POST',`/api/jobs/${j1.id}/retry`,undefined,400);
  await req('POST',`/api/jobs/${j1.id}/accept`,{version:1},400);
  await req('POST',`/api/jobs/${j1.id}/feedback`,{version:1,feedback:'sửa'},400);
  await req('POST',`/api/jobs/${j1.id}/approve`,{version:99},400);

  // 5) Reject job 2 and guard against approve/retry
  const rej=await req('POST',`/api/jobs/${d2.jobId}/reject`,{version:1,feedback:'Không cần nữa'});
  assert.equal(rej.status,'rejected');
  await req('POST',`/api/jobs/${d2.jobId}/approve`,{version:1},400);
  await req('POST',`/api/jobs/${d2.jobId}/retry`,undefined,400);

  // 6) Approve race test: two simultaneous approvals -> exactly one succeeds
  const approveCalls=await Promise.all([
   fetch('http://127.0.0.1:'+app.server.address().port+`/api/jobs/${j1.id}/approve`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1})}),
   fetch('http://127.0.0.1:'+app.server.address().port+`/api/jobs/${j1.id}/approve`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1})}),
  ]);
  const statuses=approveCalls.map(r=>r.status).sort();
  assert.deepEqual(statuses,[200,400]);

  for(let i=0;i<20;i++){await new Promise(r=>setTimeout(r,30));const cur=(await req('GET','/api/jobs')).find(x=>x.id===j1.id);if(cur.status!=='running')break;}
  let cur=(await req('GET','/api/jobs')).find(x=>x.id===j1.id);
  assert.equal(cur.status,'blocked');
  assert.equal(cur.versions.length,1);
  assert.equal(cur.versions[0].draft,'Bản nháp v1 có số liệu');
  assert.equal(typeof cur.versions[0].review,'string');
  assert.equal(typeof cur.versions[0].leader,'string');
  assert.ok(seenPrompts.slice(1).some(p=>p.includes('1234')&&p.includes('THIẾU')));
  assert.ok(!seenPrompts.slice(1).some(p=>p.includes('UNUSED_RAW_CACHE_SENTINEL')));

  // Cannot accept blocked
  await req('POST',`/api/jobs/${j1.id}/accept`,{version:1},400);
  // Cannot retry blocked
  await req('POST',`/api/jobs/${j1.id}/retry`,undefined,400);

  // 7) Feedback requires text, moves to revision_pending without running worker
  await req('POST',`/api/jobs/${j1.id}/feedback`,{version:1,feedback:''},400);
  const callsBeforeFb=seenPrompts.length;
  const fbRes=await req('POST',`/api/jobs/${j1.id}/feedback`,{version:1,feedback:'Bổ sung số liệu GSC thiếu'});
  assert.equal(fbRes.status,'revision_pending');
  assert.equal(fbRes.version,2);
  assert.equal(seenPrompts.length,callsBeforeFb);

  // 8) Approve v2 separately -> ready -> accept internally without overwriting content_item
  await req('POST',`/api/jobs/${j1.id}/approve`,{version:1},400);
  await req('POST',`/api/jobs/${j1.id}/approve`,{version:2});
  for(let i=0;i<20;i++){await new Promise(r=>setTimeout(r,30));cur=(await req('GET','/api/jobs')).find(x=>x.id===j1.id);if(cur.status!=='running')break;}
  assert.equal(cur.status,'ready');
  assert.equal(cur.versions.length,2);
  assert.equal(cur.versions[0].draft,'Bản nháp v1 có số liệu');
  assert.equal(cur.versions[1].draft,'Bản nháp v2 hoàn chỉnh');
  assert.equal(cur.versions[1].feedback,'Bổ sung số liệu GSC thiếu');

  const acc=await req('POST',`/api/jobs/${j1.id}/accept`,{version:2});
  assert.equal(acc.status,'approved');
  assert.equal(app.context(item.id).item.body,originalBody);

  // 9) Persistence across restart & usage tracking
  await stop();await start();
  const afterRestart=(await req('GET','/api/jobs')).find(x=>x.id===j1.id);
  assert.equal(afterRestart.status,'approved');
  assert.equal(afterRestart.versions.length,2);
  const dash=app.dashboard();
  assert.ok(dash.leaderUsage.some(u=>u.session.startsWith('crew-'+j1.id)));
 }finally{
  mock.close();
  await stop();
  rmSync(root,{recursive:true,force:true});
 }
});

test('crew() ghi usage cho plan khi AI được dùng để lập kế hoạch',async()=>{
 const db=new DatabaseSync(':memory:');db.exec('create table usage(a,b,c,d,e,f,g)');
 const team=crew(db,()=>{},async()=>({text:'ok',usage:{total_tokens:1}}));
 const {jobId}=team.start({
  session:'u',
  message:'viết bài',
  material:'m',
  plan:{summary:'p',steps:['Leader'],estimate:500,sources:[],model:'gemini-helium-medium',usage:{input_tokens:12,output_tokens:8,total_tokens:20}},
 });
 const rows=db.prepare('SELECT * FROM usage WHERE b=?').all('crew-plan-'+jobId);
 assert.equal(rows.length,1);
 assert.equal(rows[0].c,'gemini-helium-medium');
 assert.equal(rows[0].d,12);
 assert.equal(rows[0].e,8);
 await tick();
});

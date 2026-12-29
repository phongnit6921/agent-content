import {crew} from './crew.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {setImmediate as tick} from 'node:timers/promises';
const plan={write:true,research:true,brief:'SEO'};
const yes={pass:true,issues:[],note:'Đã xem',unverified:false};
const no={...yes,unverified:true};
const input={session:'unit',message:'nghiên cứu và viết bài SEO',skills:{},material:'test'};
function fixture(sequence){
 const db=new DatabaseSync(':memory:');db.exec('create table usage(a,b,c,d,e,f,g)');
 const messages=[];
 const team=crew(db,(...x)=>messages.push(x),async(p,signal)=>{
 const r=sequence.shift();if(r===null)throw Error('hết hạn mức');
 if(r===false)return new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(Error('stop'))));
 return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:3}}
 });
 return {team,messages,db}
}
test('Duyệt kế hoạch mới chạy, đạt sau 2 cổng QC rồi accept nội bộ',async()=>{
 const prompts=[];
 const db=new DatabaseSync(':memory:');db.exec('create table usage(a,b,c,d,e,f,g)');
 const messages=[];
 const sequence=[plan,'nguồn','nháp',yes,yes];
 const team=crew(db,(...x)=>messages.push(x),async(p)=>{
  prompts.push(p);
  const r=sequence.shift();
  return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:3}};
 });
 const {jobId,job}=team.start(input);
 assert.equal(job.status,'pending_approval');
 assert.equal(job.version,1);
 assert.equal(prompts.length,0);
 assert.equal(job.plan.model,'deterministic');
 assert.ok(job.plan.estimate>0);
 assert.ok(job.plan.sources.some(s=>/GA4.*THIẾU/i.test(s)));
 assert.ok(job.plan.sources.some(s=>/GSC.*THIẾU/i.test(s)));
 team.approve(jobId,{version:1});
 await tick();
 const j=team.list()[0];
 assert.equal(j.status,'ready');
 assert.equal(j.steps.length,5);
 assert.equal(j.versions.length,1);
 assert.equal(j.versions[0].draft,'nháp');
 assert.equal(typeof j.versions[0].review,'string');
 assert.equal(typeof j.versions[0].leader,'string');
 assert.equal(messages.length,2);
 assert.match(j.answer,/nháp/);
 team.accept(jobId,{version:1});
 assert.equal(team.list()[0].status,'approved');
});
test('Không tự viết lại khi trượt QC, lưu nháp bất biến và sửa theo góp ý ở v2',async()=>{
 const prompts=[];
 const db=new DatabaseSync(':memory:');db.exec('create table usage(a,b,c,d,e,f,g)');
 const sequence=[plan,'nguồn','nháp',no,yes,plan,'nguồn 2','đã sửa',yes,yes];
 const team=crew(db,()=>{},async(p)=>{
  prompts.push(p);
  const r=sequence.shift();
  return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:3}};
 });
 const {jobId}=team.start(input);
 team.approve(jobId,{version:1});
 await tick();
 let j=team.list()[0];
 assert.equal(j.status,'blocked');
 assert.equal(j.steps.length,5);
 assert.equal(prompts.length,5);
 assert.ok(!j.answer.includes('nháp'));
 assert.ok(!j.steps[2].text);
 assert.equal(j.versions.length,1);
 assert.equal(j.versions[0].draft,'nháp');
 assert.ok(j.versions[0].review.length>0);
 assert.ok(j.versions[0].leader.length>0);
 assert.throws(()=>team.accept(jobId,{version:1}));
 assert.throws(()=>team.feedback(jobId,{version:1,feedback:'   '}));
 team.feedback(jobId,{version:1,feedback:'Bổ sung nguồn Bộ Y tế'});
 j=team.list()[0];
 assert.equal(j.status,'revision_pending');
 assert.equal(j.version,2);
 assert.equal(prompts.length,5);
 assert.throws(()=>team.approve(jobId,{version:1}));
 team.approve(jobId,{version:2});
 await tick();
 j=team.list()[0];
 assert.equal(j.status,'ready');
 assert.equal(j.versions.length,2);
 assert.equal(j.versions[0].draft,'nháp');
 assert.equal(j.versions[1].draft,'đã sửa');
 assert.equal(j.versions[1].feedback,'Bổ sung nguồn Bộ Y tế');
 assert.ok(prompts.slice(5).some(p=>p.includes('Bổ sung nguồn Bộ Y tế')));
});
test('Thử lại bước lỗi, không gọi lại bước đạt và chặn retry khi chưa duyệt',async()=>{
 const {team}=fixture([plan,null,'nguồn','bài',yes,yes]);
 const {jobId}=team.start(input);
 assert.throws(()=>team.control(jobId,'retry'));
 team.approve(jobId,{version:1});
 await tick();
 assert.equal(team.list()[0].status,'failed');
 team.control(jobId,'retry');
 await tick();
 assert.equal(team.list()[0].status,'ready');
 assert.equal(team.list()[0].steps.length,6);
});
test('Dừng và mở lại không tự chạy',async()=>{
 const {team,db}=fixture([false]);
 const {jobId}=team.start(input);
 team.approve(jobId,{version:1});
 team.control(jobId,'stop');
 await tick();
 assert.equal(crew(db,()=>{}).list()[0].status,'stopped');
});
test('Tuân thủ bước đã duyệt, revision luôn có Biên tập và legacy không bypass approval',async()=>{
 // 1) Plan without Nghiên cứu / Biên tập: LLM cannot add unapproved research or write
 const db1=new DatabaseSync(':memory:');db1.exec('create table usage(a,b,c,d,e,f,g)');
 const seq1=[{research:true,write:true,brief:'Rà soát'},yes,yes];
 const t1=crew(db1,()=>{},async()=>({text:JSON.stringify(seq1.shift()),usage:{total_tokens:2}}));
 const {jobId:id1}=t1.start({
  session:'u1',
  message:'kiểm tra',
  material:'m',
  plan:{summary:'Chỉ rà soát',steps:['Leader: phân tích','Kiểm duyệt (QC 1)','Leader kiểm tra (QC 2)'],estimate:500,sources:[],model:'agy:gemini-helium-medium'},
 });
 t1.approve(id1,{version:1});
 await tick();
 const j1=t1.get(id1);
 assert.equal(j1.status,'ready');
 assert.deepEqual(j1.steps.map(s=>s.role),['Leader','Kiểm duyệt','Leader kiểm tra']);

 // 2) Feedback on non-write plan must include Biên tập in v2 and pass previous draft + feedback
 const prompts2=[];
 t1.feedback(id1,{version:1,feedback:'Sửa câu mở đầu'});
 const j1v2=t1.get(id1);
 assert.equal(j1v2.status,'revision_pending');
 assert.ok(j1v2.plan.steps.some(s=>/Biên tập/i.test(s)));
 const seq2=[{research:false,write:false,brief:'Sửa theo góp ý'},'Bản sửa v2',yes,yes];
 const t1b=crew(db1,()=>{},async(p)=>{prompts2.push(p);const r=seq2.shift();return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:2}}});
 t1b.approve(id1,{version:2});
 await tick();
 const j1Done=t1b.get(id1);
 assert.equal(j1Done.status,'ready');
 assert.deepEqual(j1Done.steps.filter(s=>s.version===2).map(s=>s.role),['Leader','Biên tập','Kiểm duyệt','Leader kiểm tra']);
 assert.ok(prompts2[1].includes('Sửa câu mở đầu')&&prompts2[1].includes('Rà soát'));

 // 3) Plan with Biên tập: LLM cannot silently skip planned writing
 const db2=new DatabaseSync(':memory:');db2.exec('create table usage(a,b,c,d,e,f,g)');
 const seq3=[{research:false,write:false,brief:'Brief'},'Bản nháp bắt buộc',yes,yes];
 const t2=crew(db2,()=>{},async()=>{const r=seq3.shift();return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:2}}});
 const {jobId:id2}=t2.start({
  session:'u2',
  message:'viết bài',
  material:'m',
  plan:{summary:'Viết',steps:['Leader: phân tích','Biên tập: viết bài','Kiểm duyệt (QC 1)','Leader kiểm tra (QC 2)'],estimate:500,sources:[],model:'agy:gemini-helium-medium'},
 });
 t2.approve(id2,{version:1});
 await tick();
 assert.deepEqual(t2.get(id2).steps.map(s=>s.role),['Leader','Biên tập','Kiểm duyệt','Leader kiểm tra']);

 // 4) Legacy assignment lacking versions/version/approvedVersion must not throw or bypass approval
 const db3=new DatabaseSync(':memory:');db3.exec('create table usage(a,b,c,d,e,f,g)');
 db3.exec('CREATE TABLE IF NOT EXISTS assignments(id TEXT PRIMARY KEY, data TEXT)');
 db3.prepare('INSERT INTO assignments VALUES(?,?)').run('legacy-1',JSON.stringify({id:'legacy-1',session:'old',message:'cũ',status:'failed',at:new Date().toISOString()}));
 const t3=crew(db3,()=>{},async()=>({text:'ok',usage:{total_tokens:1}}));
 const leg=t3.get('legacy-1');
 assert.equal(leg.version,1);
 assert.equal(leg.plan,null);
 assert.deepEqual(leg.versions,[]);
 assert.throws(()=>t3.control('legacy-1','retry'),/chưa được duyệt/);
});

test('Long article & revision feedback không bị cắt, không nhân đôi, không sửa feedback v cũ, legacy reject khi thiếu version',async()=>{
 const longArticle='A'.repeat(10300)+'_END_ORIGINAL';
 const longDraft='B'.repeat(10500)+'_END_DRAFT';
 const longFeedback='F'.repeat(3200)+'_END_FEEDBACK';
 const prompts=[];
 const seq=[
  {research:false,write:true,brief:'Viết v1'},
  longDraft,
  yes,
  yes,
  {research:false,write:true,brief:'Sửa v2'},
  'Bản sửa v2 ngắn gọn',
  yes,
  yes,
 ];
 const db=new DatabaseSync(':memory:');db.exec('create table usage(a,b,c,d,e,f,g)');
 const team=crew(db,()=>{},async(p)=>{
  prompts.push(p);
  const r=seq.shift();
  return {text:typeof r==='string'?r:JSON.stringify(r),usage:{total_tokens:5}};
 });
 const {jobId,job}=team.start({
  session:'long',
  message:'Chỉnh sửa bài dài giữ nguyên ý chính',
  material:JSON.stringify({title:'Bài dài',version:'v1',article:longArticle,dna:'DNA chuẩn',docs:[{title:'Doc',body:'D'.repeat(3000)}]}),
  plan:{summary:'Sửa bài dài',steps:['Leader: phân tích','Biên tập: viết','Kiểm duyệt (QC 1)','Leader kiểm tra (QC 2)'],estimate:100,sources:[],model:'agy:gemini-helium-medium'},
 });
 const initialEstimate=job.plan.estimate;
 team.approve(jobId,{version:1});
 await tick();
 // v1: Biên tập nhận đủ bài gốc, QC nhận đủ draft nhưng không nhân đôi bài gốc
 assert.ok(prompts[1].includes(longArticle));
 assert.ok(prompts[2].includes(longDraft));
 assert.ok(!prompts[2].includes('_END_ORIGINAL'));
 assert.ok(prompts[3].includes(longDraft));
 assert.ok(!prompts[3].includes('_END_ORIGINAL'));
 // Góp ý v2: không mutate v1.feedback, cập nhật estimate theo draft cũ
 team.feedback(jobId,{version:1,feedback:longFeedback});
 const v2Pending=team.get(jobId);
 assert.equal(v2Pending.versions[0].feedback,'');
 assert.ok(v2Pending.plan.estimate>initialEstimate);
 team.approve(jobId,{version:2});
 await tick();
 // v2: Biên tập nhận đủ previous draft + feedback, không nhân đôi bài gốc
 assert.ok(prompts[5].includes(longDraft));
 assert.ok(prompts[5].includes(longFeedback));
 assert.ok(!prompts[5].includes('_END_ORIGINAL'));
 // QC v2 nhận đủ draft mới nhưng không nhân đôi draft cũ hay bài gốc
 assert.ok(prompts[6].includes('Bản sửa v2 ngắn gọn'));
 assert.ok(!prompts[6].includes('_END_DRAFT'));
 assert.ok(!prompts[6].includes('_END_ORIGINAL'));
 assert.equal(team.get(jobId).versions[0].feedback,'');
 assert.equal(team.get(jobId).versions[1].feedback,longFeedback);

 // Essential input > MAX_PROMPT phải báo lỗi rõ ràng thay vì cắt bớt
 const dbOver=new DatabaseSync(':memory:');dbOver.exec('create table usage(a,b,c,d,e,f,g)');
 const overTeam=crew(dbOver,()=>{},async()=>({text:'should not run',usage:{total_tokens:1}}));
 const {jobId:overId}=overTeam.start({
  session:'over',
  message:'M'.repeat(26000),
  material:'x',
  plan:{summary:'Quá dài',steps:['Leader'],estimate:100,sources:[],model:'agy:gemini-helium-medium'},
 });
 overTeam.approve(overId,{version:1});
 await tick();
 const overJob=overTeam.get(overId);
 assert.equal(overJob.status,'failed');
 assert.match(overJob.steps[0].error||'',/quá dài/i);

 // Legacy ready/blocked không có versions phải bị từ chối feedback/accept và plan=null
 const dbLeg=new DatabaseSync(':memory:');dbLeg.exec('create table usage(a,b,c,d,e,f,g)');
 dbLeg.exec('CREATE TABLE IF NOT EXISTS assignments(id TEXT PRIMARY KEY, data TEXT)');
 dbLeg.prepare('INSERT INTO assignments VALUES(?,?)').run('leg-ready',JSON.stringify({id:'leg-ready',session:'old',message:'cũ',status:'ready',at:new Date().toISOString()}));
 const legTeam=crew(dbLeg,()=>{},async()=>({text:'ok',usage:{total_tokens:1}}));
 assert.equal(legTeam.get('leg-ready').plan,null);
 assert.throws(()=>legTeam.accept('leg-ready',{version:1}),/Chưa có bản nháp/);
 assert.throws(()=>legTeam.feedback('leg-ready',{version:1,feedback:'sửa'}),/Chưa có bản nháp/);
});

process.env.TOMEC_TEXT_ENGINE='hermes';
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,copyFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import http from 'node:http';
test('Phase 2.0 • tra cứu, chọn bài, lỗi model và thiếu usage',async()=>{
 const tmp=mkdtempSync(join(tmpdir(),'leader20-'));
 copyFileSync('server.mjs',join(tmp,'server.mjs'));
 copyFileSync('crew.mjs',join(tmp,'crew.mjs'));
 process.env.TOMEC_SOURCE=join(process.cwd(),'data/snapshot');
 process.env.TOMEC_DB=join(process.env.TOMEC_SOURCE,'tomec.db');
 let calls=0;
 const mock=http.createServer((req,res)=>{calls++;res.end(JSON.stringify({choices:[{message:{content:calls===1?'Provider said: HTTP 400':'OK'}}]}))});
 await new Promise(r=>mock.listen(0,'127.0.0.1',r));
 process.env.HERMES_URL='http://127.0.0.1:'+mock.address().port;
 process.env.HERMES_KEY='fake';
 const app=await import(pathToFileURL(join(tmp,'server.mjs')));
 await new Promise(r=>app.server.listen(0,'127.0.0.1',r));
 try{
 const url='http://127.0.0.1:'+app.server.address().port+'/api/';
 const post=async(message,contentId)=> (await fetch(url+'chat',{method:'POST',body:JSON.stringify({session:'probe-test',message,contentId})})).json();
 const id=app.dashboard().content[0].id;
 for(const q of ['Điểm bài viết này?','Tiêu đề','Trạng thái'])assert.equal((await post(q,id)).details.local,true);
 assert.ok((await post('Điểm bài xét nghiệm máu')).details.choices.length>1);
 await fetch(url+'history?session=probe-test');await fetch(url+'dashboard');assert.equal(calls,0);
 assert.ok((await post('Phân tích bài này',id)).error);
 assert.equal((await post('Phân tích bài này',id)).details.usage,null);
 assert.equal(app.dashboard().leaderUsage.length,1);
 mock.close();assert.equal((await (await fetch(url+'team')).json()).online,false);
 }finally{mock.close();app.server.close();app.closeLocal();rmSync(tmp,{recursive:true,force:true})}
});

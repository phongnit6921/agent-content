process.env.TOMEC_TEXT_ENGINE='hermes';
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,copyFileSync,rmSync,cpSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {backup,DatabaseSync} from 'node:sqlite';
import http from 'node:http';
test('Khôi phục bản sao, kiểm thử API thủ công và khởi động lại',async()=>{
 const root=mkdtempSync(join(tmpdir(),'phase21-')),dest=join(root,'data/snapshot');
 mkdirSync(dest,{recursive:true});
 for(const f of ['server.mjs','production.mjs','crew.mjs'])copyFileSync(f,join(root,f));
 for(const f of ['assets','data','manifest.json'])cpSync('data/snapshot/'+f,join(dest,f),{recursive:true});
 const source=new DatabaseSync('data/snapshot/tomec.db',{readOnly:true});
 await backup(source,join(dest,'tomec.db'));
 const restore=new DatabaseSync(join(dest,'tomec.db'));
 assert.equal(restore.prepare('pragma integrity_check').get().integrity_check,'ok');
 for(const table of ['content_item','review_score','dna_profile','assistant_message','knowledge_doc','post']){
 const sql='select * from '+table+' order by rowid';
 assert.deepEqual(restore.prepare(sql).all(),source.prepare(sql).all())}
 restore.close();source.close();
 copyFileSync('codex-image.mjs',join(root,'codex-image-real.mjs'));
 await import(pathToFileURL(join(root,'codex-image-real.mjs')));
 const {writeFileSync}=await import('node:fs');
 writeFileSync(join(root,'codex-image.mjs'),'export async function runCodexImage(){return {model:"fake",usage:{input:1,output:1,cached:0}}}');
 let calls=0;
 const mock=http.createServer((req,res)=>{calls++;res.end(JSON.stringify({choices:[{message:{content:calls<3?'Bản nháp':JSON.stringify({total:91,verdict:'pass',fatalFindings:[]})}}]}))});
 await new Promise(r=>mock.listen(0,'127.0.0.1',r));
 process.env.HERMES_URL='http://127.0.0.1:'+mock.address().port;
 process.env.HERMES_KEY='fake';delete process.env.TOMEC_DB;
 let app;
 async function start(){app=await import(pathToFileURL(join(root,'server.mjs')).href+'?'+Math.random());await new Promise(r=>app.server.listen(0,'127.0.0.1',r))}
 async function stop(){await new Promise(r=>app.server.close(r));app.closeLocal()}
 try{
 await start();
 async function post(path,body,code=200){
 const r=await fetch('http://127.0.0.1:'+app.server.address().port+'/api/'+path,{method:'POST',body:JSON.stringify(body)});
 const result=await r.json();assert.equal(r.status,code,result.error);return result}
 const blocked=app.dashboard().content.find(x=>x.status==='blocked'&&x.verdict==='pass');
 await post('content/'+blocked.id,{action:'approve',updatedAt:blocked.updated_at},400);
 const {id}=await post('draft',{title:'Kiểm thử'});
 const run=(action,extra={})=>post('content/'+id,{action,updatedAt:app.context(id).item.updated_at,...extra});
 await run('research');const draft=await run('write');
 assert.equal(calls,2);assert.equal(app.context(id).images.length,0);
 await run('edit',{title:'Kiểm thử',body:draft.text});await run('image');await run('score');await run('approve');await run('publish');await run('publish');
 await stop();await start();assert.equal(calls,3);assert.equal(app.context(id).mock,true);assert.equal(app.context(id).images.length,1);
 }finally{mock.close();await stop();rmSync(root,{recursive:true,force:true})}
});

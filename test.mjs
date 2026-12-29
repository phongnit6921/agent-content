import test from 'node:test';
import assert from 'node:assert/strict';
import { server, dashboard, context } from './server.mjs';
import { mkdtempSync, mkdirSync, copyFileSync, cpSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { backup, DatabaseSync } from 'node:sqlite';
test('Đọc dữ liệu TOMEC và bài viết', () => {
  const data = dashboard();
  assert.ok(Array.isArray(data.content));
  assert.ok(data.skills.length > 0);
  if (data.content.length) assert.equal(context(data.content[0].id).item.id,data.content[0].id);
});
test('Sửa bài chỉ trên bản sao và chặn ghi đè dữ liệu mới', async () => {
  const root=dirname(fileURLToPath(import.meta.url));
  const tmp=mkdtempSync(join(tmpdir(),'tomec-test-'));
  let srv, app;
  try {
    mkdirSync(join(tmp,'data/snapshot'),{recursive:true});
    copyFileSync(join(root,'server.mjs'),join(tmp,'server.mjs'));
    copyFileSync(join(root,'crew.mjs'),join(tmp,'crew.mjs'));
    copyFileSync(join(root,'data/snapshot/manifest.json'),join(tmp,'data/snapshot/manifest.json'));
    cpSync(join(root,'data/snapshot/assets'),join(tmp,'data/snapshot/assets'),{recursive:true});
    const src=new DatabaseSync(join(root,'data/snapshot/tomec.db'),{readOnly:true});
    try { await backup(src,join(tmp,'data/snapshot/tomec.db')); } finally { src.close(); }
    app=await import(pathToFileURL(join(tmp,'server.mjs')).href);
    srv=app.server;
    await new Promise(r=>srv.listen(0,'127.0.0.1',r));
    const item=app.context(app.dashboard().content[0].id).item;
    const url='http://127.0.0.1:'+srv.address().port+'/api/content/'+item.id;
    const post=()=>fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'edit',title:item.title,body:item.body+' test',updatedAt:item.updated_at})});
    assert.equal((await post()).status,200);
    assert.equal((await post()).status,400);
    assert.notEqual(app.context(item.id).item.body,item.body);
    assert.equal(context(item.id).item.body,item.body);
  } finally {
    if (srv?.listening) await new Promise(r=>srv.close(r));
    app?.closeLocal();
    rmSync(tmp,{recursive:true,force:true});
  }
});
test('Dashboard chỉ đọc, không gọi AI', async () => {
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  try {
    const base='http://127.0.0.1:'+server.address().port;
    assert.equal((await fetch(base+'/')).status,200);
    assert.equal((await fetch(base+'/api/dashboard')).status,200);
    assert.equal((await fetch(base+'/api/dashboard',{method:'POST'})).status,404);
  } finally { await new Promise(r=>server.close(r)); }
});

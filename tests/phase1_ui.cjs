// Test-only in-memory bundle exposes the real viewport's matrices to the harness.
// Run with Node from FORM root: node tests/phase1_ui.cjs <playwright module> <python> <skp> <camera> <new output dir>
const {chromium}=require(process.argv[2]),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const [python,model,camera,out]=process.argv.slice(3)
const pose=JSON.parse(fs.readFileSync(camera))
fs.mkdirSync(out)
const save=(name,data)=>fs.writeFileSync(path.join(out,name),data,{flag:'wx'})
const probe=`
globalThis.probe={
 pose(p){
   cam.position.fromArray(p.eye)
   cam.up.set(0,1,0)
   cam.lookAt(cam.position.clone().add(new T.Vector3(...p.forward)))
   cam.fov=p.fov
   sync()
 },
 info(){
   return {pose:remember(cam),world:cam.matrixWorld.toArray(),projection:cam.projectionMatrix.toArray(),
     view:projectCamera(lockedCamera||cam,1536,32,.85,.82,false),triangles:r.info.render.triangles}
 },
 png(){
   r.setPixelRatio(1);r.setSize(1536,1024,false);draw()
   const data=r.domElement.toDataURL()
   resize()
   return data
 }
}`
const built=require('esbuild').buildSync({stdin:{contents:fs.readFileSync('source/engine.js','utf8')+probe, resolveDir:path.resolve('source')},bundle:true,write:false,minify:true}).outputFiles[0].text
const content=fs.readFileSync('source/index.html','utf8').replace('</html>','')+'<script>'+built+'</script></html>'
const server=require('node:child_process').spawn(python,['-B','start.py','--headless'],{stdio:['pipe','pipe','inherit']})
const lines=require('node:readline').createInterface({input:server.stdout})
;(async()=>{
 let browser
 try {
 const url=await new Promise((resolve,reject)=>{lines.on('line',line=>{if(line.startsWith('http://127.0.0.1:'))resolve(line)});server.on('exit',()=>reject(Error('Server exited')))})
 browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
 const page=await browser.newPage({viewport:{width:1440,height:1000}})
 await page.route(url,route=>route.fulfill({contentType:'text/html',body:content}),{times:1})
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 await page.goto(url)
 const result={loads:[],chrome:browser.version()}
 for(let i=0;i<2;i++){
  const t=performance.now()
  const response=page.waitForResponse(r=>r.request().method()==='POST',{timeout:150000})
  await page.setInputFiles('#file',model)
  const res=await response
  assert(res.ok(),String(res.status()))
  await res.finished()
  const received=performance.now()-t
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('열기 완료')&&!document.querySelector('#open').disabled,null,{timeout:60000})
  await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(true)))))
  result.loads.push({receive_ms:received,first_view_ms:performance.now()-t})
  console.log(result.loads[i])
 }
 await page.evaluate(p=>probe.pose(p),pose)
 const state=()=>page.evaluate(()=>probe.info())
 const initial=await state()
 await page.click('#pin')
 await page.focus('#fov')
 await page.keyboard.press('ArrowRight')
 assert.notEqual((await state()).pose.f,initial.pose.f)
 await page.keyboard.down('w')
 const frames=await page.evaluate(()=>new Promise(resolve=>{
   const a=[];let prev
   function step(t){if(prev)a.push(t-prev);prev=t;if(a.length<65)requestAnimationFrame(step);else resolve(a.slice(5).sort((a,b)=>a-b))}
   requestAnimationFrame(step)
 }))
 await page.keyboard.up('w')
 result.frames={n:frames.length,p50_ms:frames[29],p95_ms:frames[56]}
 assert.notDeepEqual((await state()).pose.p,initial.pose.p)
 await page.selectOption('#views','1')
 assert.deepEqual((await state()).pose,initial.pose)
 await page.click('#lockPose')
 assert(await page.isDisabled('#fov'))
 await page.mouse.move(610,472);await page.mouse.down();await page.mouse.move(720,532);await page.mouse.up()
 await page.keyboard.press('w')
 assert.deepEqual((await state()).pose,initial.pose)
 result.lock=await state()
 save('viewport.png',Buffer.from((await page.evaluate(()=>probe.png())).split(',')[1],'base64'))
 await page.screenshot({path:path.join(out,'locked.png')})
 assert.deepEqual(errors,[])
 if(process.argv.includes('--no-ai')){
   await page.selectOption('#quality','1536,32,cycles')
   await page.uncheck('#ai')
   for (const file of ['no-ai','warm']){
     const t=performance.now(), download=page.waitForEvent('download',{timeout:180000})
     await page.click('#render')
     await (await download).saveAs(path.join(out,file+'.zip'))
     result[file+'_ms']=performance.now()-t
     assert.deepEqual((await state()).pose,initial.pose)
   }
 }
 save('ui.json',JSON.stringify(result,null,2))
 console.log('PASS real SKP, FOV, movement, recall, locked drag, PNG',result.frames)
 }finally{if(browser)await browser.close();server.stdin.end('q\n')}
})().catch(e=>{console.error(e.message.replace(/http:\/\/127[^ ]+/g,'[local]'));process.exitCode=1})

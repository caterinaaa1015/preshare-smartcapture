// Explicit opt-in smoke test. No screenshots, file downloads or shutter action.
import {chromium} from '../frontend/node_modules/playwright/index.mjs'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome',headless:true})
const origin='http://127.0.0.1:8000'
try{
 const context=await browser.newContext()
 await context.grantPermissions(['camera'],{origin})
 const page=await context.newPage()
 page.setDefaultTimeout(10000)
 let samples=0, single=0
 page.on('websocket',ws=>ws.on('framereceived',({payload})=>{
    const state=JSON.parse(payload)
    if(state.received && Number.isInteger(state.face?.face_count))samples++
    if(state.received && state.face?.face_count===1 && Number.isFinite(state.face?.face_brightness))single++
 }))
 await page.goto(origin)
 await page.locator('.mode .green').waitFor()
 await page.getByRole('button',{name:'開啟攝影機'}).click()
 await page.waitForFunction(()=>document.querySelector('video').videoWidth>0||document.querySelector('.strip')?.textContent.match(/無法|遭拒|找不到/))
 const size=await page.locator('video').evaluate(v=>{window.testTrack=v.srcObject?.getVideoTracks()[0];return [v.videoWidth,v.videoHeight]})
 if(!size[0])throw new Error(await page.locator('.strip').textContent())
 await page.waitForFunction(()=>document.querySelector('video').currentTime>2)
 await page.getByRole('button',{name:'關閉相機'}).click()
 await page.waitForFunction(()=>window.testTrack.readyState==='ended'&&!document.querySelector('video').srcObject)
 console.log({size,samples,single,released:true})
 assert(samples>0)
}finally{await browser.close()}

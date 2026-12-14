async page=>{
 const url='http://127.0.0.1:8112';const get=async path=>(await page.request.get(url+'/api/'+path)).json();
 const cameras=await get('cameras');
 const alignment=await page.evaluate(cameras=>cameras.map(c=>{
   const image=Array.from(document.querySelectorAll('.preview-surface canvas[aria-label]')).find(el=>el.getAttribute('aria-label')==='Video '+c.name);
   if(!image)return {id:c.id,ok:false};const roi=image.nextElementSibling;const ctx=roi.getContext('2d'); const a=image.getBoundingClientRect(), b=roi.getBoundingClientRect();
   const aligned=a.x===b.x&&a.y===b.y&&a.width===b.width&&a.height===b.height&&roi.width===image.width&&roi.height===image.height&&getComputedStyle(roi).objectFit===getComputedStyle(image).objectFit;
   const vertices=c.zones.flatMap(z=>z.points).map(([x,y])=>{const d=ctx.getImageData(Math.round(x*roi.width)-4,Math.round(y*roi.height)-4,9,9).data;for(let i=0;i<d.length;i+=4)if(d[i]>220&&d[i+1]>160&&d[i+2]<150&&d[i+3]>50)return true;return false});
   return {id:c.id,aligned,vertices,width:image.width,height:image.height,ok:aligned&&vertices.length>=3&&vertices.every(Boolean)};
 }),cameras);
 const list=await get('events?size=100'); const e=list.items.find(e=>e.video_url && e.details.object_label==='person')||list.items.find(e=>e.video_url);
 if(!e)return {total:list.total,ready:false};
 await page.getByRole('button',{name:'Mở '+e.camera_name,exact:true}).click();await page.waitForTimeout(1300);
 const shown=await page.locator('.recent-event').count();
 await page.goto(url+'/events?camera_id='+e.camera_id+'&id='+e.id);
 await page.waitForTimeout(1500);
 const visible=await page.locator('video.evidence').count();
 const media=visible?await page.locator('video.evidence').evaluate(async v=>{v.muted=true;await v.play();await new Promise(r=>setTimeout(r,1200));return {w:v.videoWidth,h:v.videoHeight,position:v.currentTime,duration:v.duration,jpg:document.querySelector('img.evidence')?.naturalWidth}}):null;
 return {alignment,total:list.total,shown,visible,media,event:await get('events/'+e.id)};
}

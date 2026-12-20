const $ = selector => document.querySelector(selector);
const displayIcons={
 work:['...##...','..#..#..','.######.','#......#','#......#','#......#','#......#','.######.'],
 person:['...##...','..#..#..','..#..#..','...##...','........','.######.','#......#','#......#'],
 more:['........','########','........','........','########','........','........','########'],
 close:['#......#','.#....#.','..#..#..','...##...','...##...','..#..#..','.#....#.','#......#'],
 next:['...#....','....#...','.....#..','.######.','.######.','.....#..','....#...','...#....']
};
function pixels(key,scale=16){
 const extent=displayIcons[key].length*2;
 const grid=displayIcons[key].map((r,y)=>Array.from(r,(v,x)=>v==='#'?'<circle cx="'+(x*2+1)+'" cy="'+(y*2+1)+'" r=".93"/>':'').join('')).join('');
 return '<svg aria-hidden="true" width="'+scale+'" height="'+scale+'" viewBox="0 0 '+extent+' '+extent+'" fill="currentColor">'+grid+'</svg>'
}
// Match painted bounds, independent of each font’s ascender and line box.
async function fitNavInk(head,closeMenu){
 const labels=[...head.querySelectorAll('.c-actions nav :is(button,a)')];
 await document.fonts.load('400 100px CMono','FAQ COMMUNITY');
 if(!head.isConnected)return;
 const ctx=document.createElement('canvas').getContext('2d');
 for(const button of labels){
  const label=document.createElement('span');
  label.className='nav-ink';
  label.textContent=button.textContent;
  ctx.font='400 100px '+getComputedStyle(button).fontFamily;
  const m=ctx.measureText(label.textContent.toUpperCase());
  const a=m.actualBoundingBoxAscent,d=m.actualBoundingBoxDescent;
  if(!(a+d>0))continue;
  // 1.06 em at 16px. Keep the original horizontal advances and spacing.
  label.style.setProperty('--ink-scale',106/(a+d));
  label.style.setProperty('--ink-offset',(.53*(a-d)/(a+d))+'em');
  const baseline=document.createElement('i');
  label.append(baseline);
  button.replaceChildren(label);
 }
 const nav=head.querySelector('.c-actions nav');
 const observer=new ResizeObserver(()=>{
 if(!head.isConnected){observer.disconnect();return}
 if(!nav.offsetWidth)return;
 closeMenu();
 for(const marker of nav.querySelectorAll('.nav-ink i')){
  const label=marker.parentElement;
  label.style.setProperty('--baseline',marker.offsetTop+'px');
 }
 });
 observer.observe(nav);
}
function bindLanding(){
 const head=$('.c-head'), nav=$('#cMobile'), toggle=$('#cToggle');
 const notice=head.querySelector('.c-notice');
 const trackLight=matchMedia('(hover:hover) and (prefers-reduced-motion:no-preference)');
 function lightAtPointer(event){
  if(!trackLight.matches || event.pointerType==='touch')return;
  notice.style.setProperty('--light-x',event.offsetX+'px');
  notice.style.setProperty('--light-y',event.offsetY+'px');
 }
 notice.addEventListener('pointerenter',lightAtPointer);
 notice.addEventListener('pointermove',lightAtPointer);
 function menu(open){
  nav.hidden=!open;
  toggle.setAttribute('aria-expanded',String(open));
  toggle.setAttribute('aria-label',open?'收起导航':'展开导航');
  toggle.innerHTML=pixels(open?'close':'more')
 }
 toggle.onclick=()=>menu(nav.hidden);
 head.onkeydown=e=>{if(e.key==='Escape'&&!nav.hidden){menu(false);toggle.focus()}};
 head.addEventListener('focusout',e=>{if(!head.contains(e.relatedTarget)&&e.relatedTarget&&!nav.hidden)menu(false)});
 head.addEventListener('click',e=>{if(!nav.hidden&&e.target.closest('button,a'))menu(false)});
 $('.c-home').addEventListener('pointerdown',()=>{if(!nav.hidden)menu(false)});
 fitNavInk(head,()=>{if(!nav.hidden)menu(false)});
}

const info = {
  run: ["开始使用 First100", "公开网页用于预览宣传首页。完整工作台需要在本机启动 Python 服务并连接浏览器账号。", "查看源码与运行方式", "https://github.com/yushengw0702-prog/first100#在本机运行工作台"],
  products: ["产品", "First100 帮你分析产品、找到目标用户，并制定招募计划。你可以粘贴产品链接、上传资料，或直接描述产品。"],
  audience: ["用户", "以 FlowNote 为例，适合邀请经常开会的产品经理、客户销售顾问和远程团队负责人。", "FlowNote 示例", "https://github.com/yushengw0702-prog/first100#在本机运行工作台"],
  how: ["流程", "01　用户输入\n02　确认产品信息\n03　确认画像报告\n04　宣传素材\n05　用户招募\n06　体验与访谈\n07　研究报告\n08　知识库"],
  faq: ["FAQ", "如何开始？\n点击「加入招募」，粘贴产品链接、上传资料或直接描述产品。\n\n确认计划会自动发出邀请吗？\n不会。确认宣传素材后，点击「开始招募」查找候选人。核对人选后，点击「开始建联」才会发出邀请。"],
  community: ["First100 Community", "100个热爱者>1万个试用者"],
  profile: ["本机工作台", "研究任务和草稿保存在这台 Mac 上。", "我的任务", "https://github.com/yushengw0702-prog/first100#在本机运行工作台"],
};

for (const icon of document.querySelectorAll("[data-icon]")) {
  icon.outerHTML = pixels(icon.dataset.icon, icon.dataset.icon === "next" ? 14 : 16);
}
// Copy plain labels before the desktop-only typography adjustments.
for (const link of $(".c-actions nav").children) {
  $("#cMobile").insertBefore(link.cloneNode(true), $("#cMobile").lastElementChild);
}
const dialog = $("#pop");
$(".c-head").addEventListener("click", event => {
  const button = event.target.closest("[data-info]");
  if (!button) return;
  event.preventDefault();
  const [title, copy, label = "加入招募", href = "https://github.com/yushengw0702-prog/first100#在本机运行工作台"] = info[button.dataset.info];
  $("#infoTitle").textContent = title;
  $("#infoCopy").textContent = copy;
  $("#infoAction").textContent = label;
  $("#infoAction").href = href;
  dialog.showModal();
});
dialog.addEventListener("click", event => {
  if (event.target !== dialog) return;
  const box = dialog.getBoundingClientRect();
  if (event.clientX < box.left || event.clientX > box.right ||
      event.clientY < box.top || event.clientY > box.bottom) dialog.close();
});
bindLanding();
// Paint the original poster first. The isolated 3D scene fades in when ready.
requestAnimationFrame(() => requestAnimationFrame(() => {
  $(".c-stack").src = "scene.html";
}));

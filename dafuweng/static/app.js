let MAP='std',BOARD=MAPS.std.board,L=40,S=10,lanUrl='';      // 当前地图、总格数、每边格数
const $=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const GC={A:'#8a5a3b',B:'#58b3dd',C:'#cf4f9b',D:'#ec8a24',E:'#d93636',F:'#d9b400',G:'#259a51',H:'#2b4fa8',I:'#7a5bd0',J:'#17a2a2',R:'#444',U:'#8a94a0'};
const PC=['#e5484d','#2f7de1','#1f9d57','#a34fd0','#e88a00','#0f9d9d'],IC={go:'🏁',jail:'🚔',park:'🎁',gojail:'👮',chance:'❓',chest:'🃏',tax:'💸',gift:'🧧',rail:'🚄',util:'💡'};
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}},del(k){try{localStorage.removeItem(k)}catch(e){}}};
let ME=null,V=null,ES=null,face='🐼',lastEv=-1,pos=[],q=[],busy=false,skew=0,mute=store.get('mute')==='1',dlgKind='',tr=null,ac=null,lastTurnKey='',seenOver=false,sig='';
const FACES=['🐼','🦊','🐯','🐸','🐧','🦄','🐙','🐲','🐱','🐶','🐰','🐷'];
// 自定义头像：mypic 是本机保存的 base64 JPEG；其他人的头像按“房间/玩家/版本”从服务器取
let mypic=store.get('pic')||'',usePic=!!mypic&&store.get('usepic')!=='0';
const img=s=>`<img class="av" alt="" src="${s}">`;
function av(id,f){const m=V&&V.members.find(m=>m.id===id);return m&&m.pic?img(`/avatar/${V.code}/${m.id}/${m.pic}`):esc(f)}
async function shrink(file){const b=await createImageBitmap(file),c=document.createElement('canvas'),s=Math.min(b.width,b.height),x=c.getContext('2d');c.width=c.height=128;x.fillStyle='#fff';x.fillRect(0,0,128,128);x.imageSmoothingQuality='high';
 x.drawImage(b,(b.width-s)/2,(b.height-s)/2,s,s,0,0,128,128);b.close();return c.toDataURL('image/jpeg',.85).split(',')[1]}
const sendPic=(p,as)=>post('/avatar',{room:ME.room,key:ME.key,img:p,as});let picFor='';      // picFor：正在给本机的哪位玩家换头像
$('upf').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f)return;let p;try{p=await shrink(f)}catch(x){return toast('这张图片打不开，换一张 JPG 或 PNG 试试')}
 if(ME&&picFor&&picFor!==ME.id)try{await sendPic(p,picFor);return toast('头像已更新')}catch(x){return toast(x.message)}
 mypic=p;usePic=true;store.set('pic',p);store.set('usepic','1');if(ME)try{await sendPic(p);toast('头像已更新')}catch(x){toast(x.message)}else home()};
$('upb').onclick=()=>{if(mypic&&!usePic){usePic=true;store.set('usepic','1');home()}else $('upf').click()};
function toast(t){const e=$('toast');e.textContent=t;e.style.display='block';clearTimeout(toast.t);toast.t=setTimeout(()=>e.style.display='none',2600)}
function beep(f,d=.09,ty='triangle',w=0){if(mute)return;try{ac=ac||new(window.AudioContext||window.webkitAudioContext)();const o=ac.createOscillator(),g=ac.createGain(),t=ac.currentTime+w;o.type=ty;o.frequency.value=f;g.gain.setValueAtTime(.12,t);g.gain.exponentialRampToValueAtTime(.001,t+d);o.connect(g).connect(ac.destination);o.start(t);o.stop(t+d)}catch(e){}}
async function post(u,b,signal){const r=await fetch(u,{signal,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});let j={};try{j=await r.json()}catch(e){}if(!r.ok)throw Error(j.err||'服务器没有响应');return j}
// as：代表本机哪位玩家操作，默认是当前该行动的那位
async function act(a,d={},as){if(!as&&V&&V.game){const i=mi();if(i>=0)as=V.game.ps[i].id}try{await post('/act',{room:ME.room,key:ME.key,a,as,...d});return true}catch(e){toast(e.message);return false}}
function show(w){for(const i of['home','lobby','game'])$(i).hidden=i!==w}
function home(){show('home');$('faces').innerHTML=FACES.map(f=>`<button data-f="${f}" class="${f===face&&!usePic?'on':''}">${f}</button>`).join('');$('upb').className='up'+(usePic?' on':'');$('upb').innerHTML=mypic?img('data:image/jpeg;base64,'+mypic)+(usePic?'正在使用我的图片 · 点击更换':'使用我的图片'):'📷 上传图片作为头像'}
$('faces').onclick=e=>{const f=e.target.dataset.f;if(f){face=f;usePic=false;store.set('usepic','0');home()}};
async function enter(u,room){const n=$('nm').value.trim();if(!n)return toast('先起个昵称吧');store.set('nm',n);try{ME=await post(u,{name:n,face,room});store.set('me:'+ME.room,JSON.stringify(ME));if(usePic)try{await sendPic(mypic)}catch(e){toast('头像上传失败：'+e.message)}history.replaceState(0,'','#'+ME.room);connect()}catch(e){toast(e.message)}}
$('mk').onclick=()=>enter('/create');$('jn').onclick=()=>enter('/join',$('cd').value.trim().toUpperCase());
const TAB=Math.random().toString(36).slice(2,12);      // 标识这个网页，重连时让服务器替换掉旧连接
function connect(){if(ES)ES.close();lastEv=-1;q=[];const es=ES=new EventSource(`/events?room=${ME.room}&key=${encodeURIComponent(ME.key)}&tab=${TAB}`);let got=false;
 es.onmessage=e=>{got=true;q.push(JSON.parse(e.data));pump()};
 es.onerror=()=>{if(ES!==es)return;if(es.readyState===2)setTimeout(()=>ES===es&&resync(true),got?1500:300);else toast('正在重新连接…')}}
function expired(){store.del('me:'+ME.room);$('cd').value=ME.room;if(ES)ES.close();ME=V=ES=null;if($('dlg').open)close_();hideTip();home();toast('房间已失效，请重新加入')}
// 切回游戏、网络恢复或设备唤醒时：马上报一次心跳，再重建连接拿最新局面；连不上就一直重试
let syncing=false,must=false,hidAt=0,beatAt=Date.now();
async function resync(force){must=must||!!force;if(!ME||syncing)return;syncing=true;const me=ME;let bad=0;
 try{while(ME===me&&!document.hidden){const c=new AbortController(),t=setTimeout(()=>c.abort(),4000);
  try{await post('/act',{room:me.room,key:me.key,a:'ping'},c.signal)}catch(x){if(ME!==me)return;if(/没有这个房间|身份失效/.test(x.message))return expired();if(!bad++)toast('正在重新连接…');await new Promise(r=>setTimeout(r,1000));continue}finally{clearTimeout(t)}
  if(ME!==me)return;if(must||bad||!ES||ES.readyState!==1)connect();must=false;if(bad)toast('已重新连接');return}}finally{syncing=false}}
document.addEventListener('visibilitychange',()=>{if(document.hidden)hidAt=Date.now();else resync(Date.now()-hidAt>3000)});
addEventListener('pageshow',e=>{if(e.persisted)resync(true)});addEventListener('online',()=>resync(true));
setInterval(()=>{const n=Date.now(),slept=n-beatAt>60000;beatAt=n;if(slept&&!document.hidden)return resync(true);if(ME&&V)post('/act',{room:ME.room,key:ME.key,a:'ping'}).catch(()=>{})},20000);
const wait=ms=>new Promise(r=>setTimeout(r,document.hidden?0:ms));
async function pump(){if(busy)return;busy=true;try{while(q.length){const v=q.shift();try{await apply(v)}catch(e){console.error(e)}}}finally{busy=false}}
async function apply(v){
 const g=v.game;if(!g){hideTip();if(V&&V.game&&$('dlg').open)close_();V=v;lastEv=-1;seenOver=false;pos=[];show('lobby');return lobby()}
 skew=Date.now()/1000-g.now;const first=lastEv<0||!pos.length;V=v;show('game');if(dlgKind==='local')close_();
 const fk='fp:'+v.code+':'+g.start;if(g.phase!=='over'&&!store.get(fk))store.set(fk,g.commit);
 if(first){if(g.map!==MAP||!$('mid')){MAP=g.map;BOARD=MAPS[MAP].board;L=BOARD.length;S=L/4;build()}lastCity=[];pos=g.ps.map(p=>p.pos);lastEv=g.evn;tokens()}
 else{const evs=g.ev.filter(e=>e.i>lastEv);lastEv=g.evn;if(q.length<6&&evs.length<=24&&!document.hidden)for(const e of evs)await play(e,g);pos=g.ps.map(p=>p.pos)}
 render()}
const CALM=matchMedia('(prefers-reduced-motion:reduce)').matches;
const at=i=>{const[x,y]=xy(i);return[x,y]},MID=[50,62],put=(c,x,y)=>{const e=document.createElement('div');e.className=c;e.style.left=x+'%';e.style.top=y+'%';$('fx').append(e);return e};
const gone=(e,ms)=>setTimeout(()=>e.remove(),ms);
function coins(a,b,d){if(CALM||document.hidden)return;const n=Math.min(9,2+Math.floor(d/600));for(let i=0;i<n;i++){const e=put('coin',0,0),j=()=>(Math.random()-.5)*4,dx=j(),dy=j();e.innerHTML=ART.svg('coin');const T=(p,s)=>`translate(${p[0]+dx}cqw,${p[1]+dy}cqw) scale(${s}) rotateY(${s*400}deg)`;
  const m=[(a[0]+b[0])/2,(a[1]+b[1])/2-10];e.style.opacity=0;const w=e.animate([{transform:T(a,.4),opacity:0},{transform:T(a,1),opacity:1,offset:.15},{transform:T(m,1.25),opacity:1,offset:.55},{transform:T(b,.6),opacity:.9}],{duration:680,delay:i*45,easing:'ease-in-out'});w.onfinish=()=>e.remove()}}
function puff(i,c){const e=put('puff',...at(i));e.style.borderColor=c;gone(e,700)}
function confetti(){if(CALM)return;for(let i=0;i<70;i++){const e=put('cf',Math.random()*100,0);e.style.background=['#e5484d','#f6cf4e','#4faa67','#3f8fd0','#a34fd0'][i%5];const x=(Math.random()-.5)*30;e.style.opacity=0;e.animate([{transform:'translate(0,-5cqw)',opacity:1},{transform:`translate(${x}cqw,105cqw) rotate(${400+Math.random()*900}deg) rotateX(900deg)`,opacity:1}],{duration:1900+Math.random()*1600,delay:Math.random()*700,easing:'cubic-bezier(.2,.4,.7,1)'}).onfinish=()=>e.remove()}}
const hop=(i,h=70,ms=150)=>{const e=$('k'+i);if(e&&!CALM)e.firstChild.animate([{transform:'none'},{transform:`translateY(-${h}%) scale(1.12)`,offset:.45},{transform:'scale(1.12,.88)',offset:.9},{transform:'none'}],{duration:ms})};
async function play(e,g){const c=PC[e.p],n=g.ps[e.p]&&g.ps[e.p].name;
 if(e.k==='dice'){stage(null);say(`${n} 掷骰…`);dice(e.d,true);for(let i=0;i<5;i++){beep(200+i*40,.04,'square');await wait(110)}await wait(330);say(`${n} 掷出 ${e.d[0]+e.d[1]} 点${e.d[0]===e.d[1]?'，对子！':''}`);await wait(220)}
 else if(e.k==='move'){pos[e.p]=e.a;const s=Math.sign(e.n),ms=Math.abs(e.n)>12?70:150;for(let i=0;i<Math.abs(e.n);i++){pos[e.p]=(pos[e.p]+s+L)%L;tokens();hop(e.p,60,ms);beep(420+i*18,.05);await wait(ms)}puff(pos[e.p],c);fly(e.p,pos[e.p])}
 else if(e.k==='jump'){$('bw').classList.add('shake');pos[e.p]=e.b;tokens();hop(e.p,260,480);beep(620,.16,'square');beep(440,.16,'square',.17);beep(620,.16,'square',.34);await wait(500);$('bw').classList.remove('shake')}
 else if(e.k==='cash'){const h=at(pos[e.p]);if(e.d>0)coins(MID,h,e.d);else coins(h,MID,-e.d);float(e.p,(e.d>0?'+':'')+e.d,e.d>0?'#0c7a43':'#c22');beep(e.d>0?880:240,.12)}
 else if(e.k==='pay'){coins(at(pos[e.p]),e.to<0?MID:at(pos[e.to]),e.d);float(e.p,'-'+e.d,'#c22');beep(240,.12);if(e.to>=0)setTimeout(()=>float(e.to,'+'+e.d,'#0c7a43'),CALM?0:520);await wait(250)}
 else if(e.k==='gift'){for(let i=0;i<14&&!CALM;i++){const x=put('coin',Math.random()*96,0);x.innerHTML=ART.svg('红包雨');x.style.width=x.style.height='9cqw';x.style.opacity=0;x.animate([{transform:'translateY(-10cqw)',opacity:1},{transform:`translateY(105cqw) rotate(${(Math.random()-.5)*300}deg)`,opacity:1}],{duration:1300,delay:Math.random()*600}).onfinish=()=>x.remove()}say(`🧧 ${n} 触发红包雨，人人有份！`);beep(880);beep(1175,.12,'triangle',.1);await wait(500)}
 else if(e.k==='card'){const x=$('cardpop');x.innerHTML=`<div><div class="f">${ART.svg(e.c==='chance'?'机会':'命运')}<span>${esc(e.t)}</span></div><div class="f bk"></div></div>`;x.style.display='grid';beep(660);await wait(1750);x.style.display='none'}
 else if(e.k==='emote')float(e.p,e.e,'#000',34);
 else if(e.k==='build'){const x=put('drop',...at(e.t));x.innerHTML=ART.svg(g.pr[e.t].h===5?'hotel':'house');gone(x,900);setTimeout(()=>puff(e.t,'#b99b6b'),CALM?0:400);beep(330,.06,'square',.4);beep(700,.1,'triangle',.5);await wait(420)}
 else if(e.k==='buy'){puff(e.t,c);const o=document.createElement('div');o.className='ow';o.style.cssText=`--o:${c};animation:pop .4s`;$('t'+e.t).append(o);$('t'+e.t)._h='';float(e.p,'🏷️ '+BOARD[e.t].n,c);beep(600);beep(900,.12,'triangle',.09);await wait(250)}
 else if(e.k==='bid')beep(500,.06);
 else if(e.k==='bust'||e.k==='reborn'){$('bw').classList.add('shake');beep(110,.7,'sawtooth');say(e.k==='bust'?`💥 ${n} 破产出局`:`🌱 ${n} 东山再起！`);await wait(600);$('bw').classList.remove('shake');if(e.k==='reborn'){hop(e.p,150,500);puff(pos[e.p],'#1f9d57');[392,523,659].forEach((f,i)=>beep(f,.12,'triangle',i*.1));await wait(400)}}
 else if(e.k==='win'){confetti();[523,659,784,1047].forEach((f,i)=>beep(f,.25,'triangle',i*.14));await wait(900)}}
// 城市经纬度（纬度, 经度）
const CITY={开罗:[30,31.2],内罗毕:[-1.3,36.8],开普敦:[-33.9,18.4],新德里:[28.6,77.2],曼谷:[13.8,100.5],吉隆坡:[3.1,101.7],利马:[-12,-77],里约:[-22.9,-43.2],哈瓦那:[23.1,-82.4],雅典:[38,23.7],里斯本:[38.7,-9.1],威尼斯:[45.4,12.3],莫斯科:[55.8,37.6],柏林:[52.5,13.4],罗马:[41.9,12.5],奥克兰:[-36.8,174.8],夏威夷:[21.3,-157.9],悉尼:[-33.9,151.2],多伦多:[43.7,-79.4],洛杉矶:[34,-118.2],旧金山:[37.8,-122.4],新加坡:[1.3,103.8],迪拜:[25.2,55.3],东京:[35.7,139.7],伦敦:[51.5,-.1],巴黎:[48.9,2.4],上海:[31.2,121.5],北京:[39.9,116.4],纽约:[40.7,-74]};
// 停在城市时，小飞机沿弧线从该玩家上一座城市飞过来
let lastCity=[];
function fly(p,t){const to=CITY[BOARD[t].n];if(!to)return;const a=lastCity[p],b=ART.geo(...to);lastCity[p]=b;const pin=$('pin'+t);if(CALM||document.hidden)return;pin.firstChild.animate([{transform:'none'},{transform:'translateY(-10px) scale(1.5)'},{transform:'none'}],{duration:600,delay:a?800:0});if(!a)return;
 const N='http://www.w3.org/2000/svg',g=document.createElementNS(N,'g'),d=`M${a}Q${(a[0]+b[0])/2} ${Math.min(a[1],b[1])-50} ${b}`;g.innerHTML=`<path d="${d}" fill="none" stroke="${PC[p]}" stroke-width="3" stroke-linecap="round" pathLength="1" stroke-dasharray="1"/><path d="M12 0L-3-3-9-11h-4l4 11-4 11h4l6-8z" fill="${PC[p]}" stroke="#fff" stroke-width="1.5"/>`;$('wm').querySelector('.world').append(g);const[w,f]=g.children,L=w.getTotalLength(),t0=performance.now();
 const step=n=>{const k=Math.min(1,(n-t0)/900),q=w.getPointAtLength(L*k),r=w.getPointAtLength(Math.max(0,L*k-2)),s=w.getPointAtLength(Math.min(L,L*k+2));w.style.strokeDashoffset=1-k;f.setAttribute('transform',`translate(${q.x} ${q.y}) rotate(${Math.atan2(s.y-r.y,s.x-r.x)*57.3})`);if(k<1&&g.isConnected)requestAnimationFrame(step);else{g.style.transition='opacity .8s';g.style.opacity=0;gone(g,900)}};requestAnimationFrame(step)}
// 起点在右下角，顺时针：下→左→上→右
function rc(i){const e=S+1;return i<=S?[e,e-i]:i<=2*S?[e-(i-S),1]:i<=3*S?[1,i-2*S+1]:[i-3*S+1,e]}
const side=i=>i<=S?'b':i<2*S?'l':i<=3*S?'u':'r';
function xy(i){const e=S+1,W=S-1+3.7,f=k=>k===1?.925:k===e?W-.925:1.85+(k-1.5),[r,c]=rc(i);return[f(c)/W*100,f(r)/W*100]}
function build(){$('bw').style.setProperty('--n',S-1);let h='';BOARD.forEach((b,i)=>{const[r,c]=rc(i),g=GC[b.g];h+=`<button class="t ${side(i)} ${i%S?'':'co'} ${b.k==='street'?'':'x'} ${b.n.length>2?'l3':''}" id="t${i}" data-t="${i}" aria-label="${b.n}" style="grid-area:${r}/${c}${b.k==='street'?`;--g:${g};--tint:color-mix(in srgb,${g} 22%,#fff)`:''}"></button>`});
 $('board').innerHTML=h+`<div id="mid"><div class="ti">环游大富翁</div><div id="wm">${ART.world()}<div id="stage"></div></div><div class="dice" id="dice">${'<div class="cube"></div>'.repeat(2)}</div><div class="talk"><div id="say"></div><div id="clk"></div></div><div id="cardpop"></div></div>`;
 const P=$('wm').querySelector('.pins');P.innerHTML=BOARD.map((b,i)=>CITY[b.n]?(([x,y])=>`<g class="pin" id="pin${i}" data-t="${i}" transform="translate(${x} ${y})"><path d="M0 0Q-9-10-9-17a9 9 0 0 1 18 0Q9-10 0 0z" fill="#fff" stroke="#33475b" stroke-width="1.5"/><circle cy="-17" r="4" fill="${GC[b.g]}"/></g>`)(ART.geo(...CITY[b.n])):'').join('');
 [...$('dice').children].forEach(e=>{e.innerHTML=[1,2,3,4,5,6].map(n=>`<div class="die ${n===1?'one':''}" style="transform:${FACE[n]} translateZ(5cqw)">${[...Array(9).keys()].map(i=>`<i class="${PIP[n].includes(i)?'d':''}"></i>`).join('')}</div>`).join('');e._r=0});dice([5,2]);
 $('board').onclick=e=>{const b=e.target.closest('[data-t]');if(b&&V&&V.game)tile(+b.dataset.t)}}
const PIP=[[],[4],[0,8],[0,4,8],[0,2,6,8],[0,2,4,6,8],[0,2,3,5,6,8]];
const FACE=['','rotateY(0deg)','rotateY(90deg)','rotateX(90deg)','rotateX(-90deg)','rotateY(-90deg)','rotateY(180deg)'],SHOW=[0,[0,0],[0,-90],[-90,0],[90,0],[0,90],[0,180]];
function dice(d,roll){[...$('dice').children].forEach((e,k)=>{if(!roll&&e._d===d[k])return;e._d=d[k];if(roll)e._r+=2+k;const[x,y]=SHOW[d[k]];e.classList.toggle('go',!!roll);e.style.transform=`rotateX(${x-8+e._r*360}deg) rotateY(${y+(x?0:8)+e._r*360}deg)`});
 if(roll){const b=$('dice');b.classList.remove('roll');void b.offsetWidth;b.classList.add('roll')}}
function stage(t,h=''){const e=$('stage'),k=t===null?'':t+h;if(e._k===k)return;e._k=k;e.style.display='none';if(t===null)return;const b=BOARD[t];e.style.setProperty('--g',GC[b.g]||'');e.innerHTML=ART.svg(b.n)+`<div>${b.n}<small>${h}</small></div>`;void e.offsetWidth;e.style.display='flex'}
function say(t){$('say').textContent=t}
function tokens(){const g=V.game,by={};let h=$('toks');g.ps.forEach((p,i)=>{let e=$('k'+i);if(!e){e=document.createElement('div');e.className='tok';e.id='k'+i;e.innerHTML='<div class="pawn"></div>';e.style.setProperty('--o',PC[i]);h.append(e)}
  const f=av(p.id,p.face);if(e._f!==f)e.firstChild.innerHTML=e._f=f;e.hidden=p.out;e.classList.toggle('cur',g.turn===i&&g.phase!=='over');e.classList.toggle('jail',!!p.jail&&pos[i]===S);if(p.out)return;(by[pos[i]]=by[pos[i]]||[]).push(e)});
 while($('k'+g.ps.length))$('k'+g.ps.length).remove();
 const u=100/(S-1+3.7);for(const t in by){const[x,y]=xy(+t),a=by[t],n=a.length,s=side(+t),co=!(t%S),v=s==='b'||s==='u';
  // 多人同格：沿格子的长边排两列，角落格更宽松
  a.forEach((e,j)=>{let dx=0,dy=0;if(n>1){const w=co?.42:v?.25:.45,d=co?.42:v?.45:.25,cols=2,rows=Math.ceil(n/2);if(co||v){dx=(j%cols?w:-w);dy=(Math.floor(j/cols)-(rows-1)/2)*d*1.1}else{dy=(j%cols?d:-d);dx=(Math.floor(j/cols)-(rows-1)/2)*w*1.1}}
   e.style.setProperty('--k',n>1&&!co?.76:n>4?.85:1);e.style.transform=`translate(${x+dx*u}cqw,${y+dy*u}cqw)`})}}
function float(p,t,c,s){const[x,y]=xy(pos[p]||0),e=put('fl',Math.min(84,Math.max(2,x-3+Math.random()*3)),Math.max(9,y-4));e.textContent=t;e.style.color=c;if(s)e.style.fontSize=s+'px';gone(e,1500)}
let shown={};
function count(g){g.ps.forEach((p,i)=>{const e=$('c'+i),k=V.code+g.start+i,a=shown[k]??p.cash,b=p.cash;shown[k]=b;if(a===b||CALM||document.hidden)return;const t0=performance.now(),pl=e.closest('.pl');pl.classList.add(b>a?'up':'dn');const f=t=>{if(!e.isConnected)return;const k=Math.min(1,(t-t0)/500);e.textContent='¥'+Math.round(a+(b-a)*k);k<1?requestAnimationFrame(f):pl.classList.remove('up','dn')};f(t0)})}
// 本机的玩家可以有好几位：mine() 是他们的座位，mi() 是其中现在该操作的那位
const own=id=>id===ME.id||V.members.some(m=>m.id===id&&m.own===ME.id),mine=()=>V.game.ps.map((p,i)=>i).filter(i=>own(V.game.ps[i].id));
const need=g=>g.phase==='over'?[]:g.trade?[g.trade.to]:g.auc?g.ps.map((p,i)=>i).filter(i=>!g.ps[i].out&&!g.auc.passed.includes(i)&&i!==g.auc.lead):[g.turn];      // 大家正在等谁
function mi(){const g=V.game,a=mine();if(a.length<2)return a[0]??-1;const n=need(g);return a.find(i=>n.includes(i)&&!g.ps[i].auto)??(a.includes(g.turn)&&!g.ps[g.turn].out?g.turn:a.find(i=>!g.ps[i].out&&!g.ps[i].auto)??a.find(i=>!g.ps[i].out)??a[0])}
function lobby(){const host=V.host===ME.id;$('lc').textContent=V.code;$('ms').innerHTML=V.members.map(m=>`<div class="mem"><span>${av(m.id,m.face)}</span><b>${esc(m.name)}</b><span class="mut sp">${m.id===V.host?'房主':m.bot?'电脑':m.own===ME.id?'本机':!m.on?'离线':m.own?'与 '+esc((V.members.find(x=>x.id===m.own)||{}).name||'')+' 同设备':''}</span>${own(m.id)?`<button class="s" data-pic="${m.id}">换头像</button>`:''}${m.id!==ME.id&&(host||own(m.id))?`<button class="s" data-k="${m.id}">移除</button>`:''}</div>`).join('');
 if(!V.members.some(m=>m.id===ME.id)){toast('你已被移出房间');return leave()}
 $('ab').hidden=!host||V.members.length>=6;$('al').hidden=V.members.length>=6;$('om').value=V.opts.minutes;$('oa').value=V.opts.aid;$('op').value=V.opts.map;$('om').disabled=$('oa').disabled=$('op').disabled=!host;$('mn').textContent=`${V.members.length}/6 人 · 将使用${MAPS[V.opts.map]?MAPS[V.opts.map].n:MAPS[V.members.length>=4?'big':'std'].n}`;$('go').disabled=!host||V.members.length<2;$('go').textContent=host?'开始游戏':'等房主开始';
 $('oh').textContent=['骰子完全随机，无任何补助。','骰子始终公平。只照顾明显落后的最后一名（5 人以上为最后两名）：过起点多领 500，租金减 10%，可领走全部公益金。','骰子始终公平。落后的最后一名（5 人以上为最后两名）：过起点多领 1000，租金减 25%，可领走全部公益金。两人局力度会偏大。'][V.opts.aid]}
// 用 localhost 打开时，发给朋友的链接要换成局域网地址
const isLocal=/^(localhost|127\.|\[::1\])/.test(location.hostname),base=()=>isLocal&&lanUrl?lanUrl:location.origin;
function showLan(a){$('lan').hidden=false;$('lan').textContent=a.length?'同一 Wi-Fi 的朋友可打开 '+a.join(' 或 '):'⚠️ 当前地址只能在这台设备上打开。没有自动找到局域网地址，请确认已连上 Wi-Fi 或开启热点；也可以点“复制邀请链接”，手动填入 IP。'}
async function info(){try{const j=await(await fetch('/info')).json();$('ver').textContent='测试版 '+j.v;if(isLocal){lanUrl=j.lan[0]||lanUrl;showLan(j.lan.length?j.lan:lanUrl?[lanUrl]:[])}else if(j.lan.length)showLan([location.origin])}catch(e){}}
info().then(()=>{if(isLocal&&lanUrl&&!ME&&location.hash.length<2)location.replace(lanUrl+'/')});
$('ms').onclick=e=>{if(e.target.dataset.pic){picFor=e.target.dataset.pic;$('upf').click()}const k=e.target.dataset.k;if(k)act('kick',{id:k})};$('ab').onclick=()=>act('addbot');
$('al').onclick=()=>{const used=V.members.map(m=>m.face);let f=FACES.find(x=>!used.includes(x));open_('local',`<h3>本机再加一人</h3><p class="mut" style="margin:0 0 10px">几个人共用这台设备，轮到谁就自动切换到谁。</p><input id="ln" maxlength="8" placeholder="TA 的昵称" aria-label="昵称"><div class="faces" id="lf">${FACES.map(x=>`<button data-f="${x}" class="${x===f?'on':''}" ${used.includes(x)?'disabled':''}>${x}</button>`).join('')}</div><button class="p" id="la" style="width:100%">加入房间</button>${X}`);
 $('lf').onclick=e=>{const x=e.target.dataset.f;if(x){f=x;[...$('lf').children].forEach(b=>b.classList.toggle('on',b.dataset.f===f))}};
 $('la').onclick=async()=>{const n=$('ln').value.trim();if(!n)return toast('先起个昵称吧');$('la').disabled=true;if(await act('addlocal',{name:n,face:f})){if(dlgKind==='local')close_()}else if($('la'))$('la').disabled=false}};$('go').onclick=()=>act('start');
$('om').onchange=$('oa').onchange=$('op').onchange=()=>act('opts',{minutes:+$('om').value,aid:+$('oa').value,map:$('op').value});
async function copy(t){try{await navigator.clipboard.writeText(t);return true}catch(e){}const x=document.createElement('textarea');x.value=t;x.style.cssText='position:fixed;opacity:0';document.body.append(x);x.select();let ok=false;try{ok=document.execCommand('copy')}catch(e){}x.remove();return ok}
// 本地地址绝不复制给别人：先现查局域网地址，查不到就请房主填写
$('cp').onclick=async()=>{await info();if(isLocal&&!lanUrl){const v=(prompt('没有自动找到局域网地址。请输入这台设备的 IP。安卓：设置 → WLAN → 点已连接的网络，看“IP 地址”；Windows：在命令行运行 ipconfig，看“IPv4 地址”','192.168.')||'').trim();if(!/^\d{1,3}(\.\d{1,3}){3}$/.test(v)||v.startsWith('127.'))return toast('没有复制：需要局域网 IP，127.0.0.1 别人打不开');lanUrl='http://'+v+':'+location.port;showLan([lanUrl])}
 const u=base()+'/#'+ME.room;if(await copy(u))toast('已复制 '+u);else prompt('复制这个链接',u)};
function leave(){if(ES)ES.close();ES=null;if(ME&&!(V&&V.game&&V.game.phase!=='over'))store.del('me:'+ME.room);ME=V=null;history.replaceState(0,'',location.pathname);home()}
$('lv').onclick=async()=>{await act('leave');leave()};$('qt').onclick=async()=>{if(V.game.phase==='over'||confirm((mine().length>1?'电脑会替本机的所有玩家继续玩。':'电脑会替你继续玩。')+'用原链接重新打开可以接回来。')){await act('leave');leave()}};
function render(){const g=V.game,me=mi();tokens();
 BOARD.forEach((b,i)=>{const r=g.pr[i],e=$('t'+i),nm=`<div>${b.n}${b.price?`<div class="pr">${b.price}</div>`:''}</div>`;
  const h=(b.k==='street'?`<div class="bar">${r.h===5?ART.svg('hotel','ht'):ART.svg('house').repeat(r.h)}</div>`:'')+ART.svg(b.n,'art')+nm+(r&&r.o>=0?`<div class="ow"></div><div class="who">${av(g.ps[r.o].id,g.ps[r.o].face)}</div>`:'');
  if(e._h!==h){e.innerHTML=h;e._h=h}e.classList.toggle('m',!!(r&&r.m));e.classList.toggle('has',!!r&&r.o>=0);e.style.setProperty('--o',r&&r.o>=0?PC[r.o]:'');const pn=$('pin'+i);if(pn){pn.firstChild.setAttribute('fill',r.o>=0?PC[r.o]:'#fff');pn.classList.toggle('own',r.o>=0)}e.classList.toggle('hi',i===g.buy||!!(g.auc&&g.auc.t===i))});
 if(g.auc)stage(g.auc.t,`🔨 当前 ¥${g.auc.bid}`);else if(g.buy!==null)stage(g.buy,`地价 ¥${BOARD[g.buy].price}`);else stage(null);
 if(g.dice)dice(g.dice);const cur=g.ps[g.turn];say(g.phase==='over'?'游戏结束':`${cur.name} 的回合`);
 $('pls').innerHTML=g.ps.map((p,i)=>`<button class="pl ${i===g.turn?'cur':''} ${p.out?'out':''}" data-p="${i}" style="border-color:${PC[i]}"><b><span class="dot" style="--o:${PC[i]}">${av(p.id,p.face)}</span> ${esc(p.name)}</b>${own(p.id)?` <span class="mut">${mine().length>1?'本机':'我'}</span>`:off(p)?' <span class="mut">离线</span>':''} ${g.weak.includes(i)?'🌱':''}${p.jail?'🚔':''}${p.cards?'🔑':''}${p.auto&&!p.out?'💤':''}${p.re&&!p.out?'🛟':''}<div><span class="c" id="c${i}">¥${p.cash}</span> <span class="mut">总 ${p.net}</span></div><div class="own">${p.out?'已破产':BOARD.map((b,t)=>g.pr[t]&&g.pr[t].o===i?`<i style="background:${GC[b.g]};${g.pr[t].m?'opacity:.3':''}"></i>`:'').join('')}</div></button>`).join('');count(g);
 const l=[...g.log.slice(-60).map(t=>`<div>${esc(t)}</div>`)].reverse().join(''),ch=V.chat.slice(-6).map(c=>`<div>💬 <b>${av(c.id,c.f)} ${esc(c.n)}</b>：${esc(c.t)}</div>`).reverse().join('');$('log').innerHTML=ch+l;
 if(!$('em').children.length)$('em').innerHTML=V.emotes.map(e=>`<button class="s" data-e="${e}">${e}</button>`).join('');
 const key=g.turn+'-'+g.round;if(g.turn===me&&key!==lastTurnKey&&g.phase==='roll'){beep(784,.12);beep(988,.18,'triangle',.12);{const b=put('',0,0);b.id='turn';b.style.cssText='--o:'+PC[me];b.textContent=mine().length>1?'轮到 '+g.ps[me].name:'轮到你了';gone(b,1400)}if(navigator.vibrate)try{navigator.vibrate(80)}catch(e){}}lastTurnKey=key;
 panel();if(dlgKind==='tile')tile(dlgKind_t);if(!$('tip').hidden)drawTip();if(dlgKind==='guide')guide();
 if(g.phase==='over'&&!seenOver){seenOver=true;over()}}
let dlgKind_t=0;
$('em').onclick=e=>{const x=e.target.dataset.e;if(x)act('emote',{e:x})};$('cf').onsubmit=e=>{e.preventDefault();const t=$('ci').value.trim();if(t){act('chat',{t});$('ci').value=''}};
$('pls').onclick=e=>{const b=e.target.closest('[data-p]');if(b)person(+b.dataset.p)};
const off=p=>{const m=V.members.find(m=>m.id===p.id);return m&&!m.bot&&!m.on};
function panel(){const g=V.game,me=mi(),p=g.ps[me],A=$('act'),multi=mine().length>1,mine_=g.turn===me;let h='',on=false;const B=(a,t,c='',x='')=>`<button class="${c}" data-a="${a}" ${x}>${t}</button>`;
 if(g.phase==='over')h=`<div class="row"><b class="sp">🏆 ${esc(g.ps[g.over.win].name)} 获胜</b>${B('result','看结算','g')}${V.host===ME.id?B('again','再来一局','p'):''}</div>`;
 else if(!p||p.out)h='<b>你已破产出局，正在观战。</b> <span class="mut">可以继续发表情和聊天。</span>';
 else if(p.auto)h=`<div class="row"><b class="sp">💤 电脑托管中</b>${B('back','我回来了','p')}</div>`;
 else if(g.trade){const t=g.trade,s=(a,c)=>[...a.map(i=>BOARD[i].n+(g.pr[i].m?'(抵押)':'')),...(c>0?['¥'+c]:[])].join('、')||'无';
  h=`<b>🤝 ${esc(g.ps[t.f].name)} → ${esc(g.ps[t.to].name)}</b><div>${esc(g.ps[t.f].name)} 给出：${s(t.give,t.cash)}</div><div>${esc(g.ps[t.to].name)} 给出：${s(t.get,-t.cash)}</div>`;
  if(t.to===me){on=true;h+=`<div class="row" style="margin-top:8px">${B('accept','接受','g',`data-id="${t.id}"`)}${B('reject','拒绝','',`data-id="${t.id}"`)}</div>`}else if(t.f===me)h+=B('cancel','撤回','s')}
 else if(g.phase==='auction'){const x=g.auc,b=BOARD[x.t],no=x.passed.includes(me);h=`<b>🔨 拍卖 ${b.n}</b> <span class="mut">原价 ${b.price}</span><div>当前 <b style="font-size:20px">¥${x.bid}</b> ${x.lead>=0?esc(g.ps[x.lead].name):'无人出价'}</div>`;
  if(!no){on=true;h+=`<div class="row" style="margin-top:6px">${[100,500,1000].map(d=>B('bid','+'+d,'g',`data-v="${x.bid+d}" ${x.lead===me||x.bid+d>p.cash?'disabled':''}`)).join('')}${B('pass','放弃','',x.lead===me?'disabled':'')}</div>`}else h+='<div class="mut">你已放弃</div>'}
 else if(!mine_)h=`<b>等 ${esc(g.ps[g.turn].name)} 操作…</b><div class="mut">点格子看详情（电脑上把鼠标移上去即可），点玩家看资产。</div>`;
 else{on=true;
  if(g.phase==='roll')h=`<div class="row">${B('roll',p.jail?`掷对子出狱（第 ${p.jail} 次）`:g.again?'🎲 对子，再掷一次':'🎲 掷骰子','p','style="flex:1;font-size:18px"')}${p.jail?B('bail','付 500 出狱','',p.cash<500?'disabled':'')+(p.cards?B('usecard','用出狱卡','g'):''):''}${B('trade','交易')}</div>`;
  if(g.phase==='buy'){const b=BOARD[g.buy];h=`<b>买下 ${b.n}？</b> <span class="mut">现金 ${p.cash}</span><div class="row" style="margin-top:6px">${B('buy','¥'+b.price+' 买下','g',p.cash<b.price?'disabled':'')}${B('skip','不买，拍卖')}${B('info','看租金','',`data-t="${g.buy}"`)}</div>`}
  if(g.phase==='debt'){const d=g.debts[0];h=`<b style="color:var(--red)">你欠 ${d.amt}（${esc(d.why)}），现金 ${p.cash}</b><div class="mut">点自己的地：卖房或抵押，凑够自动付款。</div><div class="row" style="margin-top:6px">${B('mine','筹钱','p')}${B('bust',p.re?'破产重启':'宣告破产')}</div>`}
  if(g.phase==='end')h=`<div class="row">${B('end','结束回合','p','style="flex:1;font-size:18px"')}${B('mine','我的地产')}${B('trade','交易')}</div>`}
 // 共用设备：标明现在该谁操作；换人后半秒内不接受点击，防止连点误替下一位操作
 if(multi&&on)h=`<div class="seat" style="--o:${PC[me]}">${av(p.id,p.face)} 现在由 <b>${esc(p.name)}</b> 操作</div>`+h;
 for(const i of need(g)){const x=g.ps[i];if(!x.auto&&!x.bot&&!own(x.id)&&off(x))h+=`<div class="row late" data-late="${x.id}" style="margin-top:8px"><span class="sp"></span><button class="s" data-a="sub" data-m="${x.id}">强制托管</button></div>`}
 if(A._s!==me){A._s=me;A._t=multi?performance.now():-1e4}A._id=p&&p.id;
 A.classList.toggle('me',on);if(A._h!==h)A.innerHTML=A._h=h;late()}
// 只有掉线才计时：满 60 秒房主可以强制托管；房主自己掉线满 3 分钟自动托管，期间由其他人代行房主的托管权
function late(){const hostOff=V.off[V.host]!==undefined,can=V.host===ME.id||hostOff;for(const e of document.querySelectorAll('#act [data-late]')){const p=V.game.ps.find(p=>p.id===e.dataset.late),m=V.members.find(m=>m.id===p.id),t=Math.max(0,Math.floor(Date.now()/1000-skew-(V.off[p.id]??Date.now()/1000-skew))),h=(m.own||m.id)===V.host,ok=can&&!h&&t>=V.force;
 e.firstChild.textContent=`📴 ${p.name} 掉线 ${t} 秒`+(ok?'':h?'，满 3 分钟自动托管':can?`，满 ${V.force} 秒可强制托管`:'，等 TA 回来或房主托管');e.lastChild.hidden=!ok}}
$('act').onclick=async e=>{const b=e.target.closest('[data-a]');if(!b||b.disabled||performance.now()-$('act')._t<500)return;const a=b.dataset.a,d={},as=$('act')._id;if(a==='result')return over();if(a==='info')return tile(+b.dataset.t);if(a==='mine')return person(mi());if(a==='trade')return trade();
 if(a==='bust'&&!confirm(V.game.ps[mi()].re?'清算全部资产，带 7500 现金东山再起（仅此一次）？':'确定破产出局吗？'))return;if(b.dataset.v)d.v=+b.dataset.v;if(b.dataset.id)d.id=+b.dataset.id;if(b.dataset.m)d.id=b.dataset.m;b.disabled=true;if(!await act(a,d,as))b.disabled=false};
setInterval(()=>{if(!V||!V.game||$('game').hidden)return;late();const g=V.game,n=Date.now()/1000-skew,Q=g.end_at-n,m=Math.max(0,Math.floor(Q/60)),s=Math.max(0,Math.floor(Q%60));$('clk').innerHTML=`第 ${g.round} 轮 · ${!g.end_at?'不限时':Q>0?`剩 ${m}:${String(s).padStart(2,'0')}`:'最后一轮'} · <span id="pool">公益金 ${g.pool}</span>`},300);
function open_(k,h){dlgKind=k;const d=$('dlg');d.classList.toggle('wide',k==='guide');d.innerHTML=h;if(!d.open)d.showModal()}function close_(){dlgKind='';$('dlg').close()}
$('dlg').onclose=()=>dlgKind='';$('dlg').onclick=e=>{if(e.target===$('dlg')||e.target.dataset.x)close_()};
const X='<button data-x="1" style="width:100%;margin-top:12px">关闭</button>';
// 特殊格的功能说明，地块详情与图鉴共用
const fnText=(b,m,pool)=>({go:`经过或停在这里领 ${MAPS[m].go}。`,jail:'路过无事。入狱后掷对子、付 500 或用出狱卡离开，第三次仍失败则付 500。',park:`停在这里领取一半公益金${pool===undefined?'':`（现有 ${pool}）`}；受扶弱照顾的玩家可全部领走。`,gift:'停在这里得 1000，其他每位玩家各得 200。',gojail:'直接进监狱，不领起点奖金。',chance:'抽一张机会卡。',chest:'抽一张命运卡。',tax:'缴 '+b.amt+'，进入公益金。'})[b.k];
// ---- 图鉴：全部地块与卡牌，任何时候都能看 ----
let gTab='land',gMap='',gHtml='';
const GN={A:'棕',B:'浅蓝',C:'粉',D:'橙',E:'红',F:'黄',G:'绿',H:'深蓝',I:'紫',J:'青'};
const cardFx=(k,v)=>k==='cash'?(v>0?['good',`得 ${v}`]:['bad',`付 ${-v}，进入公益金`]):k==='each'?(v>0?['good',`共得 ${v}，由其他玩家平分支付`]:['bad',`共付 ${-v}，其他玩家平分`]):k==='repair'?['bad',`每栋房付 ${v[0]}，每座酒店付 ${v[1]}，进入公益金`]:k==='jail'?['bad','直接进监狱，不领起点奖金']:k==='card'?['good','得到一张出狱卡，可留着用']:k==='back'?['',`后退 ${v} 格，并执行那一格的效果`]:['',v==='起点'?'前进到起点并领取奖金':`前进到${v}，途经起点照领奖金，到达后执行该格效果`];
function guide(){const g=V&&V.game;if(!MAPS[gMap])gMap=g?g.map:V&&MAPS[V.opts.map]?V.opts.map:V&&V.members.length<4?'std':'big';
 const M=MAPS[gMap],B=M.board,live=g&&g.map===gMap,who=t=>live&&g.pr[t].o>=0?` <span class="dot" style="--o:${PC[g.pr[t].o]}" title="${esc(g.ps[g.pr[t].o].name)}">${av(g.ps[g.pr[t].o].id,g.ps[g.pr[t].o].face)}</span>`:'';
 const tab=(k,t)=>`<button class="s ${gTab===k?'on':''}" data-gt="${k}" aria-pressed="${gTab===k}">${t}</button>`,maps=`<div class="row gm">地图 ${Object.entries(MAPS).map(([k,m])=>`<button class="s ${gMap===k?'on':''}" data-gm="${k}" aria-pressed="${gMap===k}">${m.n} ${m.board.length} 格</button>`).join('')}</div>`;
 const name=(t)=>`<th scope="row"><div class="gn">${ART.svg(B[t].n)}<div>${B[t].n}${who(t)}<small>¥${B[t].price}</small></div></div></th>`,of=k=>B.map((b,t)=>t).filter(t=>B[t].k===k);
 const table=(c,title,note,head,rows)=>`<section style="--g:${c}"><h4>${title}<span>${note}</span></h4><table><thead><tr><th></th>${head.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></section>`;
 let h;
 if(gTab==='land'){const gs=[...new Set(of('street').map(t=>B[t].g))];h=maps+'<p class="mut">城市名下方是地价，右侧是别人停下时付的过路费。集齐同色后，空地过路费翻倍，并可以盖房。抵押可得地价的一半，赎回付 55%。'+(live?'头像表示当前主人。':'')+'</p>'
   +gs.map(k=>{const ts=of('street').filter(t=>B[t].g===k);return table(GC[k],GN[k]+'色组',`盖房每栋 ${B[ts[0]].cost}`,['空地','1 栋','2 栋','3 栋','4 栋','酒店'],ts.map(t=>`<tr>${name(t)}${B[t].rent.map(x=>`<td>${x}</td>`).join('')}</tr>`).join(''))}).join('')
   +table(GC.R,'交通枢纽','按主人拥有的数量收费',['1 个','2 个','3 个','4 个'],of('rail').map(t=>`<tr>${name(t)}${[0,1,2,3].map(k=>`<td>${RAIL*2**k}</td>`).join('')}</tr>`).join(''))
   +table(GC.U,'公用事业','按骰子点数收费',M.util.map((x,k)=>k+1+' 个'),of('util').map(t=>`<tr>${name(t)}${M.util.map(x=>`<td>点数×${x}</td>`).join('')}</tr>`).join(''))}
 else if(gTab==='fn'){const seen={};B.forEach(b=>{if(!b.price)(seen[b.n]=seen[b.n]||[b,0])[1]++});h=maps+'<div class="gl">'+Object.values(seen).map(([b,n])=>`<div>${ART.svg(b.n)}<div><b>${b.n}</b> <span class="mut">${n} 格</span><p>${fnText(b,gMap,live?g.pool:undefined)}</p></div></div>`).join('')+'</div>'}
 else{const n=gTab==='chance'?'机会':'命运',C=CARDS[gTab];h=`<p class="mut">共 ${C.length} 张，洗牌后依次抽，全部抽完才重新洗牌，所以一叠抽完之前不会重复。</p><div class="gl">`+C.map(([t,k,v])=>{const[c,x]=cardFx(k,v);return`<div>${ART.svg(n)}<div><b>${esc(t)}</b><p class="${c}">${x}</p></div></div>`}).join('')+'</div>'}
 h=`<div class="gh"><div class="row"><h3 class="sp" style="margin:0">📖 图鉴</h3><button class="s" id="gx" data-x="1">关闭</button></div><div class="row gt">${tab('land','地块价格')}${tab('fn','特殊格')}${tab('chance','机会')}${tab('chest','命运')}</div></div>${h}`;if(dlgKind!=='guide'||gHtml!==h)open_('guide',gHtml=h);guideTurn()}
// 看图鉴时轮到自己，关闭按钮会变成提醒
function guideTurn(){const x=$('gx');if(dlgKind!=='guide'||!x)return;const g=V&&V.game,m=g&&g.phase!=='over'&&(g.trade?g.trade.to===mi():g.phase==='auction'?mi()>=0&&!g.ps[mi()].out&&!g.auc.passed.includes(mi())&&g.auc.lead!==mi():g.turn===mi());x.textContent=m?(g.phase==='auction'?'正在拍卖，返回游戏':'轮到你了，返回游戏'):'关闭';x.classList.toggle('p',!!m)}
document.addEventListener('click',e=>{const d=e.target.dataset||{};if(d.guide){gMap='';guide()}else if(d.gt||d.gm){if(d.gt)gTab=d.gt;else gMap=d.gm;guide();$('dlg').scrollTop=0}});
// 地块详情：手机点击（弹窗）与电脑悬停（浮层）共用同一份内容
const card=b=>`<div class="tc" style="--g:${GC[b.g]||'var(--gold)'}">${ART.svg(b.n,'big')}</div>`;
function detail(i){const b=BOARD[i],g=V.game,r=g.pr[i],here=g.ps.filter(p=>!p.out&&p.pos===i),who=here.length?`<p class="mut">在这里：${here.map(p=>av(p.id,p.face)+' '+esc(p.name)).join('、')}</p>`:'';
 if(!r)return card(b)+`<h3>${b.n}</h3><p>${fnText(b,MAP,g.pool)}</p>`+who;
 const G=BOARD.map((x,t)=>t).filter(t=>BOARD[t].g===b.g),n=r.o<0?0:G.filter(t=>g.pr[t].o===r.o).length,all=n===G.length;let rows;
 if(b.k==='street')rows=[['空地',b.rent[0]],['集齐同色',b.rent[0]*2],...[1,2,3,4].map(k=>[k+' 栋房',b.rent[k]]),['酒店',b.rent[5]]].map((x,k)=>[...x,r.o>=0&&!r.m&&(r.h?k===r.h+1:k===(all?1:0))]);
 else if(b.k==='rail')rows=[1,2,3,4].map(k=>[`拥有 ${k} 个交通枢纽`,RAIL*2**(k-1),k===n&&!r.m]);else rows=MAPS[MAP].util.map((x,k)=>[`拥有 ${k+1} 个`,'点数×'+x,k+1===n&&!r.m]);
 const now=rows.find(x=>x[2]),o=r.o>=0&&g.ps[r.o];
 return card(b)+`<h3>${b.n} <span class="mut">地价 ¥${b.price}</span></h3><p>${o?`<b style="color:${PC[r.o]}">●</b> 归 ${av(o.id,o.face)} ${esc(o.name)} · ${r.m?'已抵押，不收过路费':`当前过路费 <b>${now[1]}</b>`}`:'无主，停在这里可以购买'}</p>
 <table>${rows.map(x=>`<tr class="${x[2]?'on':''}"><td>${x[0]}</td><td>${x[1]}</td></tr>`).join('')}</table><p class="mut">${b.cost?`盖房每栋 ${b.cost} · `:''}抵押可得 ${Math.floor(b.price/2)} · 赎回 ${Math.floor(b.price*55/100)}</p>
 <div class="same">${b.k==='street'?'同色':'同类'}：${G.map(t=>`<span style="--o:${g.pr[t].o<0?'#b9b3a2':PC[g.pr[t].o]}" class="${t===i?'on':''}">${BOARD[t].n}</span>`).join('')}</div>`+who}
function tile(i){dlgKind_t=i;hideTip();const b=BOARD[i],g=V.game,r=g.pr[i],me=mi();let bt='';
 if(r&&r.o===me&&me>=0&&g.turn===me&&['roll','end','debt'].includes(g.phase)&&!g.trade){const all=!BOARD.some((x,t)=>x.g===b.g&&g.pr[t].o!==me),c=(a,t)=>`<button class="s g" data-m="${a}">${t}</button>`;bt='<div class="row" style="margin-top:10px">';
  if(g.phase!=='debt'){if(b.k==='street'&&all&&r.h<5&&!r.m)bt+=c('build','盖房 -'+b.cost);if(r.m)bt+=c('unmort','赎回 -'+Math.floor(b.price*55/100))}if(r.h)bt+=c('sell','卖房 +'+b.cost/2);if(!r.m&&!r.h)bt+=c('mort','抵押 +'+Math.floor(b.price/2));bt+='</div>'}
 open_('tile',detail(i)+bt+X)}
// 电脑：鼠标停在格子或地图图钉上（键盘 Tab 聚焦也行）显示浮层；触屏走点击弹窗
let tipT=-1,tipE=null,tipW=0;
function hideTip(){clearTimeout(tipW);tipT=-1;tipE=null;$('tip').hidden=true}
function drawTip(){const t=$('tip');if(tipT<0||!V||!V.game||!tipE.isConnected)return hideTip();const h=detail(tipT);if(t._h!==h)t.innerHTML=t._h=h;t.hidden=false;
 const a=tipE.getBoundingClientRect(),w=t.offsetWidth,k=t.offsetHeight,W=innerWidth,H=innerHeight,m=$('board').getBoundingClientRect(),cx=a.left+a.width/2,cy=a.top+a.height/2;
 // 浮层朝棋盘中心一侧展开，不挡住所指的格子
 let x=cx-w/2,y=cy-k/2;const dx=(cx-m.left)/m.width-.5,dy=(cy-m.top)/m.height-.5;if(Math.abs(dx)>=Math.abs(dy))x=dx<0?a.right+8:a.left-w-8;else y=dy<0?a.bottom+8:a.top-k-8;
 t.style.left=Math.max(6,Math.min(W-w-6,x))+'px';t.style.top=Math.max(6,Math.min(H-k-6,y))+'px'}
function showTip(e,ms){if(!V||!V.game||$('dlg').open)return;const b=e.target.closest('[data-t]');if(!b)return hideTip();if(+b.dataset.t===tipT&&b===tipE)return;clearTimeout(tipW);const first=$('tip').hidden;tipT=+b.dataset.t;tipE=b;tipW=setTimeout(drawTip,first?ms:30)}
$('board').addEventListener('pointerover',e=>{if(e.pointerType==='mouse')showTip(e,180)});$('board').addEventListener('pointerleave',hideTip);
$('board').addEventListener('focusin',e=>{if(e.target.matches(':focus-visible'))showTip(e,0)});$('board').addEventListener('focusout',hideTip);addEventListener('scroll',hideTip,{passive:true});
$('dlg').addEventListener('click',e=>{const m=e.target.dataset.m,t=e.target.dataset.o;if(m)act(m,{t:dlgKind_t});if(t)tile(+t);if(e.target.dataset.tp)trade(+e.target.dataset.tp);const s=e.target.dataset.sub,b=e.target.dataset.back;if(s||b){close_();s?act('sub',{id:s}):act('back',{},b)}});
function person(i){const g=V.game,p=g.ps[i],me=mi();open_('person',`<h3>${av(p.id,p.face)} ${esc(p.name)}</h3><div>现金 ¥${p.cash} · 总资产 ¥${p.net} · 出狱卡 ${p.cards} · ${p.re?'🛟 还有一次再起机会':'已无再起机会'}</div><div class="mut">累计收租 ${p.st.rin} · 付租 ${p.st.rout} · 获得扶弱 ${p.st.aid}</div><div class="chips" style="margin-top:10px">${BOARD.map((b,t)=>g.pr[t]&&g.pr[t].o===i?`<button data-o="${t}" style="border-color:${GC[b.g]}">${b.n}${g.pr[t].h===5?'🏨':'🏠'.repeat(g.pr[t].h)}${g.pr[t].m?'（抵押）':''}</button>`:'').join('')||'还没有地产'}</div>${i!==me&&me>=0&&g.turn===me&&['roll','end'].includes(g.phase)&&!p.out?`<button class="g" data-tp="${i}">和TA交易</button>`:''}${g.phase==='over'||p.out||p.bot?'':own(p.id)?p.auto?`<button data-back="${p.id}">接回来自己玩</button>`:`<button data-sub="${p.id}">交给电脑代打</button>`:''}${X}`)}
function trade(to){const g=V.game,me=mi(),o=g.ps.map((p,i)=>i).filter(i=>i!==me&&!g.ps[i].out);if(!tr||to!==undefined||!o.includes(tr.to))tr={to:to??o[0],give:[],get:[],cash:0};drawTrade()}
function drawTrade(){const g=V.game,me=mi(),free=t=>BOARD[t].k!=='street'||!BOARD.some((b,x)=>b.g===BOARD[t].g&&g.pr[x].h);tr.give=tr.give.filter(t=>g.pr[t].o===me);tr.get=tr.get.filter(t=>g.pr[t].o===tr.to);
 const ch=(o,k)=>BOARD.map((b,t)=>g.pr[t]&&g.pr[t].o===o&&free(t)?`<button data-c="${k}" data-i="${t}" class="${tr[k].includes(t)?'on':''}" style="border-color:${GC[b.g]}">${b.n}${g.pr[t].m?'(押)':''}</button>`:'').join('')||'<span class="mut">没有可交易的地</span>';
 open_('trade',`<h3>🤝 交易</h3><select id="to" aria-label="交易对象">${g.ps.map((p,i)=>i!==me&&!p.out?`<option value="${i}" ${i===tr.to?'selected':''}>${p.face} ${esc(p.name)}（¥${p.cash}）</option>`:'').join('')}</select><p style="margin:10px 0 0"><b>我给出</b></p><div class="chips">${ch(me,'give')}</div><b>我要</b><div class="chips">${ch(tr.to,'get')}</div>
 <div class="row"><select id="tdir" style="flex:1;width:auto" aria-label="现金方向"><option value="1">我再付现金</option><option value="-1" ${tr.cash<0?'selected':''}>对方再付现金</option></select><input id="tc" type="number" min="0" step="100" style="flex:1;width:auto" value="${Math.abs(tr.cash)}" aria-label="金额"></div><button class="p" id="ts" style="width:100%;margin-top:12px">发出提议</button>${X}`);
 const keep=()=>tr.cash=(Math.floor(Math.abs(+$('tc').value))||0)*+$('tdir').value;$('to').onchange=e=>{trade(+e.target.value)};$('dlg').querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>{keep();const a=tr[b.dataset.c],i=+b.dataset.i;a.includes(i)?a.splice(a.indexOf(i),1):a.push(i);drawTrade()});
 $('ts').onclick=async()=>{keep();if(await act('trade',tr)){tr=null;close_()}}}
function over(){const g=V.game,o=g.ps.map((p,i)=>i).sort((a,b)=>g.ps[a].rank-g.ps[b].rank);const cnt=[0,0,0,0,0,0];g.dice_log.forEach(d=>{cnt[d[2]-1]++;cnt[d[3]-1]++});
 open_('over',`<h3>🏆 ${esc(g.ps[g.over.win].name)} 是大富翁！</h3><table>${o.map(i=>`<tr><td>${['🥇','🥈','🥉'][g.ps[i].rank-1]||g.ps[i].rank} ${av(g.ps[i].id,g.ps[i].face)} ${esc(g.ps[i].name)}</td><td>${g.ps[i].out?'破产':'¥'+g.ps[i].net}</td></tr>`).join('')}</table><h3 style="margin-top:14px">本局称号</h3>${g.over.aw.map(a=>`<div>${a.ic} <b>${a.t}</b>：${esc(g.ps[a.p].name)}（${a.v}）</div>`).join('')}
 <details style="margin-top:12px"><summary>骰子公平核对</summary><p class="mut">1–6 点出现次数：${cnt.join(' / ')}</p><p class="mut" style="word-break:break-all">开局公布的指纹：${g.commit}<br>种子：${g.seed}</p><button class="s" id="vf">在本机核对每次掷骰</button><p id="vr"></p></details>${X}`);$('vf').onclick=verify}
// 局域网 http 页面没有 crypto.subtle，所以自带一份 SHA-256
function sha256(m){const K=[],H=[],R=(x,n)=>x>>>n|x<<32-n,fr=x=>(x-Math.floor(x))*2**32|0;for(let n=2;K.length<64;n++){let ok=1;for(let i=2;i*i<=n;i++)if(n%i===0)ok=0;if(ok){if(H.length<8)H.push(fr(Math.sqrt(n)));K.push(fr(Math.cbrt(n)))}}
 const n=m.length,b=new Uint8Array((n+72>>6)<<6),v=new DataView(b.buffer);b.set(m);b[n]=128;v.setUint32(b.length-4,n*8);
 for(let o=0;o<b.length;o+=64){const w=[];for(let i=0;i<64;i++)w[i]=i<16?v.getInt32(o+i*4):(w[i-16]+(R(w[i-15],7)^R(w[i-15],18)^w[i-15]>>>3)+w[i-7]+(R(w[i-2],17)^R(w[i-2],19)^w[i-2]>>>10))|0;
  let[a,B,c,d,e,f,g,h]=H;for(let i=0;i<64;i++){const t=h+(R(e,6)^R(e,11)^R(e,25))+(e&f^~e&g)+K[i]+w[i]|0,u=(R(a,2)^R(a,13)^R(a,22))+(a&B^a&c^B&c)|0;h=g;g=f;f=e;e=d+t|0;d=c;c=B;B=a;a=t+u|0}[a,B,c,d,e,f,g,h].forEach((x,i)=>H[i]=H[i]+x|0)}
 const r=new Uint8Array(32);H.forEach((x,i)=>new DataView(r.buffer).setInt32(i*4,x));return r}
function hmac(k,m){const p=x=>{const a=new Uint8Array(64).fill(x);k.forEach((b,i)=>a[i]^=b);return a},j=(a,b)=>{const r=new Uint8Array(a.length+b.length);r.set(a);r.set(b,a.length);return r};return sha256(j(p(92),sha256(j(p(54),m))))}
function verify(){const g=V.game,E=new TextEncoder(),out=$('vr'),seed=E.encode(g.seed),key=seed.length>64?sha256(seed):seed,hx=[...sha256(seed)].map(x=>x.toString(16).padStart(2,'0')).join('');let bad=0;
 const d=c=>Number(new DataView(hmac(key,E.encode(String(c))).buffer).getBigUint64(0)%6n)+1;for(const[c,,a,b]of g.dice_log)if(d(c)!==a||d(c+1)!==b)bad++;
 const pin=store.get('fp:'+V.code+':'+g.start);out.textContent=hx===g.commit&&!bad&&(!pin||pin===g.commit)?`✅ 指纹一致，${g.dice_log.length} 次掷骰全部吻合`:'❌ 核对不通过'}
function rules(){const g=V&&V.game;open_('rules',`<h3>规则</h3><ul style="padding-left:20px;margin:0"><li>初始 15000，经过起点领 2500（52 格地图领 3000）。先手有优势，所以每晚一位出手多 500，经大量模拟校准。</li><li>停在无主地可买；不买就拍卖，人人可竞价，其他人都放弃才落槌。</li><li>每一步都不限时。只有掉线才计时：玩家掉线满 60 秒，房主可以强制让电脑托管；房主掉线满 3 分钟，自动由电脑托管。回来后随时能接手。</li><li>几个人可以共用一台设备：等待开局时点“本机再加一人”，轮到谁就自动切换到谁。</li><li>买下的地块会显示主人的颜色、头像和同色价格标签，颜色与玩家列表里的头像圈一致。</li><li>集齐同色租金翻倍，可以均匀盖房，5 级为酒店。</li><li>掷出对子再走一次，连续三次入狱。</li><li>欠款时可卖房、抵押；仍还不起就破产清算：债主只拿到变现所得，地产重新开放给所有人。</li><li>🛟 每人有一次“东山再起”：首次破产后带 7500 现金继续玩，第二次才出局。</li><li>请客、生日类卡牌总额固定，不因人多而变重。</li><li>税费和罚款进公益金，停在公益站领一半。</li><li>🧧 红包雨（52 格地图）：踩中者得 1000，其他人各得 200。</li><li>时间到后打完当前整轮，按总资产排名。</li><li>总资产 = 现金 + 地价（抵押算半价）+ 房屋成本。</li></ul><h3 style="margin-top:12px">扶弱 🌱</h3><p style="margin:0">第 4 轮起，仅帮助总资产最低且明显低于平均的那一位（在场 5 人以上时为两位）；一旦追上就停止。骰子和抽牌从不偏向任何人。</p>${g?`<p class="mut" style="word-break:break-all">本局种子指纹：${g.commit}</p>`:''}${X}`)}
$('rl').onclick=rules;const sl=()=>$('snd').textContent=mute?'🔇 声音关':'🔊 声音开';$('snd').onclick=()=>{mute=!mute;store.set('mute',mute?'1':'0');sl()};sl();
$('hero').insertAdjacentHTML('beforeend',ART.world());$('nm').value=store.get('nm')||'';face=FACES[Math.floor(Math.random()*12)];
{const c=location.hash.slice(1).toUpperCase();let m=null;try{m=JSON.parse(store.get('me:'+c))}catch(e){}if(c&&m){ME=m;connect()}else{home();if(c)$('cd').value=c}}

'use strict';
// VoxCore 0.0.1 — no imports, no CDN. The server owns world data.
const $=id=>document.getElementById(id), canvas=$('world');
const gl=canvas.getContext('webgl',{antialias:true,alpha:false});
if(!gl){$('status').textContent='WebGL недоступен';throw Error('WebGL unavailable');}
const mats=[null,{name:'Пол',color:[.40,.50,.56]},{name:'Сталь',color:[.65,.72,.75]},{name:'Стекло*',color:[.18,.71,.76]},{name:'Обшивка',color:[.78,.37,.22]},{name:'Маяк*',color:[.94,.79,.27]}];
const vert=`attribute vec3 aPosition;attribute vec3 aColor;uniform mat4 uProjection,uView;varying vec3 vColor;void main(){vColor=aColor;gl_Position=uProjection*uView*vec4(aPosition,1.0);}`;
const frag=`precision mediump float;varying vec3 vColor;void main(){gl_FragColor=vec4(vColor,1.0);}`;
function shader(type,src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;}
const program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,vert));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,frag));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));gl.useProgram(program);
const aPos=gl.getAttribLocation(program,'aPosition'),aColor=gl.getAttribLocation(program,'aColor'),uProj=gl.getUniformLocation(program,'uProjection'),uView=gl.getUniformLocation(program,'uView');gl.enableVertexAttribArray(aPos);gl.enableVertexAttribArray(aColor);gl.enable(gl.DEPTH_TEST);gl.clearColor(.055,.085,.12,1);
const blocks=new Map(), peers=new Map();let revision=0, count=0, selected=2, dirty=true, ready=false, socket, meshCount=0, playerCount=0, peerDirty=true;
const key=(x,y,z)=>`${x},${y},${z}`;
const faces=[
 {d:[1,0,0],s:.72,v:[[1,0,0],[1,1,0],[1,1,1],[1,0,1]]},
 {d:[-1,0,0],s:.85,v:[[0,0,1],[0,1,1],[0,1,0],[0,0,0]]},
 {d:[0,1,0],s:1,v:[[0,1,0],[0,1,1],[1,1,1],[1,1,0]]},
 {d:[0,-1,0],s:.45,v:[[0,0,1],[0,0,0],[1,0,0],[1,0,1]]},
 {d:[0,0,1],s:.88,v:[[1,0,1],[1,1,1],[0,1,1],[0,0,1]]},
 {d:[0,0,-1],s:.60,v:[[0,0,0],[0,1,0],[1,1,0],[1,0,0]]}
];
const tris=[0,1,2,0,2,3], mesh=gl.createBuffer(), remoteMesh=gl.createBuffer(), lines=gl.createBuffer();
function face(out,x,y,z,f,c,size=1){for(const i of tris){const v=f.v[i];out.push(x+v[0]*size,y+v[1]*size,z+v[2]*size,c[0]*f.s,c[1]*f.s,c[2]*f.s);}}
function upload(buf,arr){gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(arr),gl.DYNAMIC_DRAW);return arr.length/6;}
function rebuild(){const arr=[];for(const [k,m] of blocks){const [x,y,z]=k.split(',').map(Number);const c=mats[m].color;for(const f of faces){if(blocks.has(key(x+f.d[0],y+f.d[1],z+f.d[2])))continue;face(arr,x,y,z,f,c);}}meshCount=upload(mesh,arr);dirty=false;}
function rebuildPeers(){const arr=[];for(const p of peers.values()){for(const f of faces)face(arr,p[0]-.22,p[1]-.35,p[2]-.22,f,[.90,.28,.80],.44);}playerCount=upload(remoteMesh,arr);peerDirty=false;}
function draw(buf,n,mode=gl.TRIANGLES){if(!n)return;gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.vertexAttribPointer(aPos,3,gl.FLOAT,false,24,0);gl.vertexAttribPointer(aColor,3,gl.FLOAT,false,24,12);gl.drawArrays(mode,0,n);}
let pos=[0.5,5.0,8.2], yaw=0,pitch=-.42;const keys=new Set();
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=a=>{let l=Math.hypot(...a)||1;return a.map(v=>v/l);};
function forward(){return [Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch)];}
function view(){const f=forward(),r=norm(cross(f,[0,1,0])),u=cross(r,f);return new Float32Array([r[0],u[0],-f[0],0,r[1],u[1],-f[1],0,r[2],u[2],-f[2],0,-dot(r,pos),-dot(u,pos),dot(f,pos),1]);}
function projection(aspect){let n=.05,f=120,t=1/Math.tan(70*Math.PI/360);return new Float32Array([t/aspect,0,0,0,0,t,0,0,0,0,(f+n)/(n-f),-1,0,0,2*f*n/(n-f),0]);}
// Exact voxel traversal: the previous empty cell is the placement position.
function raycast(origin,dir,max=12){const p=origin.map(Math.floor),step=dir.map(v=>v>0?1:v<0?-1:0),delta=dir.map(v=>v?Math.abs(1/v):Infinity),next=dir.map((v,i)=>v?((step[i]>0?p[i]+1:p[i])-origin[i])/v:Infinity);let prev=null,t=0;while(t<=max){if(blocks.has(key(...p)))return {hit:[...p],prev};prev=[...p];let i=next[0]<=next[1]&&next[0]<=next[2]?0:next[1]<=next[2]?1:2;t=next[i];p[i]+=step[i];next[i]+=delta[i];}return null;}
const corners=[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]],edges=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
function outline(p){const arr=[];for(const e of edges)for(const i of e){const v=corners[i];arr.push(...v.map((n,j)=>p[j]+(n?1.005:-.005)),.72,1,.91);}draw(lines,upload(lines,arr),gl.LINES);}
function pick(n){if(!mats[n])return;selected=n;for(const b of $('palette').children)b.classList.toggle('selected',Number(b.dataset.material)===n);}
for(let i=1;i<mats.length;i++){const m=mats[i],b=document.createElement('button'),sw=document.createElement('i'),num=document.createElement('b');b.dataset.material=i;sw.style.background=`rgb(${m.color.map(v=>Math.round(v*255)).join(',')})`;num.textContent=i;b.append(sw,document.createTextNode(m.name),num);b.onclick=()=>pick(i);$('palette').append(b);}pick(selected);
function toast(s){$('toast').textContent=s;$('toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.display='none',2400);}
function send(obj){if(ready&&socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify(obj));}
function connect(){ready=false;$('status').textContent='● Подключение…';$('status').classList.add('off');socket=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws`);
 socket.onmessage=e=>{const m=JSON.parse(e.data);if(m.type==='snapshot'){blocks.clear();for(const [x,y,z,v] of m.blocks)blocks.set(key(x,y,z),v);peers.clear();for(const [id,p] of Object.entries(m.peers))peers.set(id,p);revision=m.revision;count=m.count;dirty=peerDirty=true;ready=true;$('status').textContent='● Сервер подключён';$('status').classList.remove('off');send({type:'pose',p:pos});}else if(m.type==='edit'){if(m.material)blocks.set(key(...m.p),m.material);else blocks.delete(key(...m.p));revision=m.revision;dirty=true;}else if(m.type==='pose'){peers.set(m.id,m.p);peerDirty=true;}else if(m.type==='leave'){peers.delete(m.id);peerDirty=true;count=m.count;}else if(m.type==='count'){count=m.count;}else if(m.type==='error'){toast(m.message);}};
 socket.onclose=()=>{ready=false;$('status').textContent='● Нет связи — переподключение';$('status').classList.add('off');setTimeout(connect,1500);};socket.onerror=()=>socket.close();}
connect();
function locked(){return document.pointerLockElement===canvas;}
canvas.addEventListener('mousedown',e=>{if(!locked()){if(e.button===0){try{const p=canvas.requestPointerLock();if(p?.catch)p.catch(()=>toast('Не удалось захватить курсор'));}catch{toast('Не удалось захватить курсор');}}return;}if(!ready)return;const t=raycast(pos,forward());if(!t)return;if(e.button===0)send({type:'edit',p:t.hit,material:0});else if(e.button===2&&t.prev)send({type:'edit',p:t.prev,material:selected});});
canvas.addEventListener('contextmenu',e=>e.preventDefault());document.addEventListener('pointerlockchange',()=>{$('hint').style.display=locked()?'none':'block';keys.clear();});document.addEventListener('mousemove',e=>{if(locked()){yaw+=e.movementX*.0023;pitch=Math.max(-1.52,Math.min(1.52,pitch-e.movementY*.0023));}});
window.addEventListener('keydown',e=>{if(/^Digit[1-5]$/.test(e.code))pick(Number(e.code.slice(-1)));if(locked()&&['KeyW','KeyA','KeyS','KeyD','Space','ShiftLeft','ShiftRight','ArrowUp','ArrowDown'].includes(e.code)){e.preventDefault();keys.add(e.code);}});window.addEventListener('keyup',e=>keys.delete(e.code));window.addEventListener('blur',()=>keys.clear());$('reset').onclick=()=>{pos=[.5,5,8.2];yaw=0;pitch=-.42;};
let last=performance.now(),lastPose=0,lastHUD=0;
function tick(now){const dt=Math.min(.05,(now-last)/1000);last=now;if(locked()){const f=[Math.sin(yaw),0,-Math.cos(yaw)],r=[Math.cos(yaw),0,Math.sin(yaw)],a=Number(keys.has('KeyW'))-Number(keys.has('KeyS')),b=Number(keys.has('KeyD'))-Number(keys.has('KeyA')),c=Number(keys.has('Space'))-Number(keys.has('ShiftLeft')||keys.has('ShiftRight'));const d=[f[0]*a+r[0]*b,c,f[2]*a+r[2]*b],mag=Math.hypot(...d);if(mag)pos=pos.map((v,i)=>Math.max(i===1?.1:-48,Math.min(48,v+d[i]/mag*6*dt)));}
 if(now-lastPose>100){send({type:'pose',p:pos.map(v=>Math.round(v*100)/100)});lastPose=now;}
 const w=Math.max(1,Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2))),h=Math.max(1,Math.round(canvas.clientHeight*Math.min(devicePixelRatio,2)));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.uniformMatrix4fv(uProj,false,projection(w/h));gl.uniformMatrix4fv(uView,false,view());if(dirty)rebuild();if(peerDirty)rebuildPeers();draw(mesh,meshCount);draw(remoteMesh,playerCount);const target=raycast(pos,forward());if(target)outline(target.hit);
 if(now-lastHUD>120){$('stats').textContent=`Блоков: ${blocks.size}\nРевизия: ${revision}\nПодключено: ${count}\nXYZ: ${pos.map(v=>v.toFixed(1)).join(' / ')}`;$('target').textContent=target?`Цель: ${target.hit.join(', ')} · ${mats[blocks.get(key(...target.hit))].name}`:'Цель: —';lastHUD=now;}
 requestAnimationFrame(tick);}
requestAnimationFrame(tick);

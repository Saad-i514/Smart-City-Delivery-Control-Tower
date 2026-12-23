import './style.css';
import { CityScene } from './scene';
import type { Bootstrap, Dispatch, Frame, Run, Schedule, VehicleRoute } from './types';

const $ = <T extends HTMLElement = HTMLElement>(selector: string): T => {
  const node = document.querySelector<T>(selector);
  if (!node) throw new Error(`Missing interface element: ${selector}`);
  return node;
};
const escape = (text: unknown): string => String(text).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const number = (value: number): string => new Intl.NumberFormat('en',{maximumFractionDigits:0}).format(value);
let data: Bootstrap;
let scene: CityScene | null = null;
let selectedVehicle = 'V1';
let routes: VehicleRoute[] = [];
let currentSchedule: Schedule | null = null;
let activeSchedule: Schedule | null = null;
let run: Run | null = null;
let playing: number | null = null;
let currentFrame = 0;
let ready = false;

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/${path}`, body === undefined ? undefined : {
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
  });
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try { const error=await response.json(); message=typeof error.detail==='string'?error.detail:JSON.stringify(error.detail); } catch { /* Response may not be JSON. */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function notice(message: string, error = false): void {
  const node=$('#notice');node.textContent=message;node.hidden=false;node.classList.toggle('error',error);
}
async function action(label: string, callback: () => Promise<void>): Promise<void> {
  if (!ready) { notice('The control tower is still preparing its models. Please wait.'); return; }
  const ids=['#plan-button','#run-button','#schedule-button','#risk-query-button','#dispatch-send'];
  ids.forEach(id => $(id).setAttribute('disabled',''));
  notice(label);
  try { await callback(); } catch(error) { notice(error instanceof Error ? error.message : 'The operation could not be completed.',true); }
  finally { ids.forEach(id=>$(id).removeAttribute('disabled')); }
}

const views: Record<string,{title:string;subtitle:string}> = {
  operations:{title:'Delivery control tower',subtitle:'Your fleet, routes and delivery risk. One view of the city.'},
  fleet:{title:'Fleet & scheduling',subtitle:'Assign the right parcels to the right vehicles and time slots.'},
  risk:{title:'Delivery risk laboratory',subtitle:'Inspect the learned network and reason with incomplete evidence.'},
  dispatcher:{title:'Talk to the control tower',subtitle:'Natural-language requests, grounded in your planner and models.'},
  experiments:{title:'Experiments & comparisons',subtitle:'Recorded measurements from the actual algorithms and simulator.'}
};
function switchView(name: string): void {
  document.querySelectorAll('.view').forEach(view=>view.classList.toggle('active',view.id===`${name}-view`));
  document.querySelectorAll<HTMLButtonElement>('.nav-item').forEach(button=>button.classList.toggle('active',button.dataset.view===name));
  $('#page-title').textContent=views[name].title;$('#page-subtitle').textContent=views[name].subtitle;
  $('#breadcrumb-view').textContent=name==='operations'?'OVERVIEW':name.toUpperCase();
  if (name==='experiments'&&ready) void loadExperiments();
}
document.querySelectorAll<HTMLButtonElement>('.nav-item').forEach(button=>button.addEventListener('click',()=>switchView(button.dataset.view!)));
$('#open-dispatcher').addEventListener('click',()=>switchView('dispatcher'));
$('.brand').addEventListener('click',event=>{event.preventDefault();switchView('operations');});

function renderFleet(frame?: Frame): void {
  $('#fleet-count').textContent=String(data.vehicles.length);
  $('#fleet-list').innerHTML=data.vehicles.map(vehicle=>{
    const rows=activeSchedule?.assignments.filter(a=>a.vehicle===vehicle.id)??[];
    const live=frame?.vehicles.find(v=>v.id===vehicle.id);
    const count=live?.delivered??rows.length;
    return `<div class="vehicle-item ${selectedVehicle===vehicle.id?'selected':''}" role="button" tabindex="0" data-vehicle="${escape(vehicle.id)}" aria-label="Select ${escape(vehicle.name)}"><span class="vehicle-icon" style="background:${vehicle.color}14;color:${vehicle.color}">▱</span><div class="vehicle-info"><strong>${escape(vehicle.name)}</strong><p>${escape(vehicle.id)} · ${vehicle.capabilities.map(escape).join(' / ')}</p></div><div class="vehicle-status"><span>${count} ${live?'delivered':'assigned'}</span>${escape(live?.status??(rows.length?'Scheduled':'Reserve'))}</div></div>`;
  }).join('');
  document.querySelectorAll<HTMLElement>('[data-vehicle]').forEach(node=>{
    const select=():void=>{selectedVehicle=node.dataset.vehicle!;scene?.focusVehicle(selectedVehicle);renderFleet(frame);};
    node.addEventListener('click',select);node.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' ')select();});
  });
}
function renderSchedule(schedule: Schedule, active = true): void {
  currentSchedule=schedule;
  if(active){
  activeSchedule=schedule;
  $('#metric-scheduled').textContent=`${schedule.assignments.length}`;
  $('#metric-schedule-detail').textContent=`${data.project.horizon_slots} slots · ${data.project.charging_bays} depot bays · ${schedule.unassigned} unassigned`;
  }
  $('#schedule-summary').innerHTML=`<span>Status <strong>${escape(schedule.status)}</strong></span><span><strong>${number(schedule.tried)}</strong> assignments tried</span><span><strong>${(schedule.runtime_ms/1000).toFixed(2)} s</strong> runtime</span><span><strong>${schedule.conflict_score}</strong> constraint penalty</span>${schedule.structural_note?`<p>${escape(schedule.structural_note)}</p>`:''}`;
  $('#schedule-body').innerHTML=schedule.assignments.map(row=>`<tr><td>${escape(row.id)}</td><td><strong>${escape(row.vehicle)}</strong></td><td>Stop ${row.stop}</td><td><span class="parcel-tag">${escape(row.kind)}</span></td><td>Slots ${row.window_start}–${row.window_end}</td><td>Slot ${row.slot}</td></tr>`).join('');
  renderFleet();
}
function renderRoutes(): void {
  scene?.setRoutes(routes);
  $('#route-legend').innerHTML=data.vehicles.map(v=>`<span><i style="background:${v.color}"></i>${escape(v.id)}</span>`).join('');
  if (!run) {
    $('#metric-cost').textContent=number(routes.reduce((sum,route)=>sum+(route.cost??0),0));
    $('#metric-cost-label').textContent='Preview route cost';
    $('#metric-cost-detail').textContent='Sum of displayed route objectives';
  }
}
function renderRisk(): void {
  const positions:Record<string,[number,number]>={Weather:[80,45],RushHour:[245,45],PublicEvent:[410,45],DriverFatigue:[410,175],Congestion:[165,155],Delay:[165,270]};
  const names:Record<string,string>={Weather:'Weather',RushHour:'Rush hour',PublicEvent:'Public event',DriverFatigue:'Driver fatigue',Congestion:'Congestion',Delay:'Delay'};
  const arrows=data.risk.edges.map(([a,b])=>{const [x1,y1]=positions[a],[x2,y2]=positions[b];return `<path d="M${x1},${y1+19} C${x1},${(y1+y2)/2} ${x2},${(y1+y2)/2} ${x2},${y2-21}" fill="none" stroke="#bdcbb3" stroke-width="1.4" marker-end="url(#arrow)"/>`;}).join('');
  const nodes=data.risk.nodes.map(name=>{const [x,y]=positions[name];return `<g transform="translate(${x},${y})"><rect x="-59" y="-20" rx="7" width="118" height="40" fill="${name==='Delay'?'#3c6b4d':'#f0f4e8'}" stroke="#dce6d0"/><text text-anchor="middle" dominant-baseline="middle" fill="${name==='Delay'?'#fff':'#69805a'}" font-size="11" font-family="system-ui">${names[name]}</text></g>`;}).join('');
  $('#bayes-graph').innerHTML=`<svg viewBox="0 0 500 315" role="img" aria-label="Learned six-node Bayesian delivery risk network"><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#bdcbb3"/></marker></defs>${arrows}${nodes}</svg>`;
  $('#risk-trials').textContent=`${number(data.risk.sample_count)} SIMULATOR TRIALS`;
  $('#cpt-tables').innerHTML=data.risk.nodes.map(node=>`<details><summary>${escape(names[node])} · probability table</summary><pre>${escape(JSON.stringify({probabilities:data.risk.probabilities[node],counts:data.risk.counts[node]},null,2))}</pre></details>`).join('');
}
const evidenceDefinitions=[['weather','Weather'],['rush_hour','Rush hour'],['congestion','Congestion'],['driver_fatigue','Driver fatigue'],['public_event','Public event'],['delay','Observed delay']];
$('#evidence-fields').innerHTML=evidenceDefinitions.map(([name,label])=>`<label>${label}<select id="evidence-${name}"><option value="">Unknown</option><option value="0">${name==='weather'?'Clear':'No'}</option><option value="1">${name==='weather'?'Rain':'Yes'}</option></select></label>`).join('');
function evidence(): Record<string,unknown> {
  const result:Record<string,unknown>={};
  evidenceDefinitions.forEach(([name])=>{const value=$<HTMLSelectElement>(`#evidence-${name}`).value;result[name]=value===''?null:name==='weather'?(value==='1'?'rain':'clear'):value==='1';});
  return result;
}
$('#risk-query-button').addEventListener('click',()=>void action('Computing the conditional probability…',async()=>{
  const target=$<HTMLSelectElement>('#risk-target').value;
  const sampled=Number($<HTMLSelectElement>('#sample-count').value);
  const result=await request<{probability:number;sampling:null|{probability:number|null;accepted:number;drawn:number}}> ('risk',{target,evidence:evidence(),samples:sampled});
  const sample=result.sampling;
  $('#risk-result').innerHTML=`<strong>${(result.probability*100).toFixed(2)}%</strong>P(${escape(target)} = yes | selected evidence)<br>Exact inference with pgmpy.${sample?`<br>Rejection estimate: ${sample.probability===null?'No accepted samples':(sample.probability*100).toFixed(2)+'%'} · ${number(sample.accepted)} / ${number(sample.drawn)} accepted.`:''}`;
  if(target==='Delay')$('#metric-risk').textContent=`${(result.probability*100).toFixed(1)}%`;
  const map=await request<{grid:number[][]}>('risk-map',{phase:Number($<HTMLSelectElement>('#phase-select').value),evidence:evidence()});
  scene?.setRisk(map.grid);scene?.toggleRisk(true);$<HTMLInputElement>('#risk-layer').checked=true;
  notice('Risk query completed using the learned probability tables.');
}));
$('#explaining-away').addEventListener('click',()=>void action('Comparing the explaining-away posteriors…',async()=>{
  const blank={weather:null,rush_hour:null,congestion:true,driver_fatigue:null,public_event:null,delay:null};
  const first=await request<{probability:number}>('risk',{target:'PublicEvent',evidence:blank,samples:0});
  const second=await request<{probability:number}>('risk',{target:'PublicEvent',evidence:{...blank,weather:'rain'},samples:0});
  $('#risk-result').innerHTML=`<strong>${(first.probability*100).toFixed(1)}% → ${(second.probability*100).toFixed(1)}%</strong>P(public event | congestion)<br>versus P(public event | congestion, rain).<br>Rain explains some congestion, reducing the inferred need for another cause.`;
  notice('Explaining-away comparison uses two actual exact-inference queries.');
}));

$('#plan-button').addEventListener('click',()=>void action(`Planning ${selectedVehicle} from the official depot…`,async()=>{
  const stopIds=[...document.querySelectorAll<HTMLInputElement>('#stop-checkboxes input:checked')].map(n=>Number(n.value));
  if(!stopIds.length)throw new Error('Select at least one route stop.');
  const riskAware=$<HTMLSelectElement>('#configuration').value==='C2';
  const result=await request<VehicleRoute>('plan-route',{vehicle_id:selectedVehicle,stop_ids:stopIds,
    phase:Number($<HTMLSelectElement>('#phase-select').value),risk_aware:riskAware,priority_stop:null,evidence:evidence()});
  if(result.status!=='Solved')throw new Error(`Planner stopped: ${result.status}.`);
  routes=[...routes.filter(r=>r.vehicle!==selectedVehicle),result];renderRoutes();
  notice(`${selectedVehicle}: route cost ${result.cost?.toFixed(1)}, ${result.steps} actions, ${number(result.expanded)} expanded states. This is a plan preview.`);
}));
$('#schedule-button').addEventListener('click',()=>void action('Solving parcel, vehicle and time-slot constraints…',async()=>{
  const result=await request<Schedule>('schedule',{method:$<HTMLSelectElement>('#schedule-method').value,size:$<HTMLSelectElement>('#schedule-size').value,seed:Number($<HTMLInputElement>('#day-seed').value)});
  renderSchedule(result,$<HTMLSelectElement>('#schedule-size').value==='daily');notice(`${result.method}: ${result.status}. ${result.assignments.length} assignments, ${result.unassigned} unassigned, penalty ${result.conflict_score}.`);
}));
$('#export-schedule').addEventListener('click',()=>{
  if(!currentSchedule)return;
  const columns=['Parcel','Vehicle','Stop','Class','Window start','Window end','Slot','Team'];
  const rows=currentSchedule.assignments.map(r=>[r.id,r.vehicle,r.stop,r.kind,r.window_start,r.window_end,r.slot,data.team]);
  const csv=[columns,...rows].map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n');
  const link=document.createElement('a');const url=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
  link.href=url;link.download='fleet-schedule.csv';link.click();URL.revokeObjectURL(url);
});
function showFrame(index:number):void {
  if(!run?.frames.length)return;
  currentFrame=Math.max(0,Math.min(index,run.frames.length-1));
  const frame=run.frames[currentFrame];scene?.frame(frame);renderFleet(frame);
  $<HTMLInputElement>('#replay-slider').value=String(currentFrame);
  $('#day-chip').textContent=`SLOT ${frame.slot} · ROUND ${frame.tick}`;
  $('#replay-position').textContent=`Slot ${frame.slot} · round ${frame.tick} · ${frame.delivered} delivered · cost ${number(frame.cost)}`;
  if(frame.event)$('#replay-title').textContent=frame.event;
}
function stopReplay():void {if(playing!==null)window.clearInterval(playing);playing=null;$('#play-button').textContent='▶ Play replay';}
function showRun(result:Run):void {
  run=result;stopReplay();$('#metric-fleet-label').textContent='On-time deliveries';
  $('#metric-fleet').textContent=`${result.on_time}/${result.total}`;
  $('#metric-fleet-detail').textContent=`${result.delivered} delivered · ${result.interceptions} rival interceptions`;
  $('#metric-cost-label').textContent='Simulated route cost';$('#metric-cost').textContent=number(result.total_cost);
  $('#metric-cost-detail').textContent=`${result.slips} slips · ${result.replans} planning calls`;
  $('#replay-summary').textContent=`${result.configuration} · seed ${result.seed} · ${result.reschedules} reschedules`;
  $('#replay-title').textContent='Recorded day, ready to replay';
  const slider=$<HTMLInputElement>('#replay-slider');slider.disabled=false;slider.max=String(Math.max(0,result.frames.length-1));
  $<HTMLButtonElement>('#play-button').disabled=false;showFrame(0);
  notice(`Simulated day completed. ${result.delivered}/${result.total} delivered; ${(result.on_time_rate*100).toFixed(1)}% on time. Replay shows the actual recorded positions.`);
}
$('#run-button').addEventListener('click',()=>void action('Running the integrated day: scheduling, OEL routes, slips, risk and the rival…',async()=>{
  const result=await request<Run>('simulate',{seed:Number($<HTMLInputElement>('#day-seed').value),configuration:$<HTMLSelectElement>('#configuration').value,disruptions:$<HTMLInputElement>('#include-disruptions').checked});
  showRun(result);
}));
$('#play-button').addEventListener('click',()=>{
  if(playing!==null){stopReplay();return;}
  if(!run?.frames.length)return;
  if(currentFrame>=run.frames.length-1)showFrame(0);
  $('#play-button').textContent='Ⅱ Pause replay';
  playing=window.setInterval(()=>{if(!run||currentFrame>=run.frames.length-1){stopReplay();return;}showFrame(currentFrame+1);},110);
});
$('#replay-slider').addEventListener('input',()=>{stopReplay();showFrame(Number($<HTMLInputElement>('#replay-slider').value));});
$('#routes-layer').addEventListener('change',()=>scene?.toggleRoutes($<HTMLInputElement>('#routes-layer').checked));
$('#risk-layer').addEventListener('change',()=>scene?.toggleRisk($<HTMLInputElement>('#risk-layer').checked));
$('#camera-reset').addEventListener('click',()=>scene?.resetCamera());
$('#camera-top').addEventListener('click',()=>scene?.topDown());
$('#expand-map').addEventListener('click',()=>$('.map-card').classList.toggle('expanded'));
window.addEventListener('keydown',event=>{if(event.key==='Escape')$('.map-card').classList.remove('expanded');});
function addMessage(role:'user'|'assistant',message:string):void {
  const node=document.createElement('div');node.className=role==='user'?'user-message':'assistant-message';
  node.innerHTML=`<span class="message-avatar">${role==='user'?'YOU':'✳'}</span><div><strong>${role==='user'?'You':'Control tower'}</strong><p>${escape(message)}</p></div>`;
  $('#chat-messages').append(node);$('#chat-messages').scrollTop=$('#chat-messages').scrollHeight;
}
$('#dispatch-form').addEventListener('submit',event=>{event.preventDefault();void action('OpenAI is selecting and validating the required tools…',async()=>{
  const input=$<HTMLTextAreaElement>('#dispatch-message');const message=input.value.trim();if(!message)return;
  addMessage('user',message);input.value='';
  const result=await request<Dispatch>('dispatch',{message});addMessage('assistant',result.answer);
  $('#tool-audit').innerHTML=result.calls.map(call=>`<div class="audit-record"><strong>${escape(call.tool)} · ${call.validated?'✓ validated':'✕ rejected'}</strong><pre>${escape(JSON.stringify(call.arguments,null,2))}</pre><details><summary>Tool result</summary><pre>${escape(JSON.stringify(call.result,null,2))}</pre></details></div>`).join('')||'<span class="muted">No tool was executed. The dispatcher may need clarification.</span>';
  for(const artifact of result.artifacts??[]){
    if(artifact.tool==='simulate')showRun(artifact.data as Run);
    if(artifact.tool==='reschedule')renderSchedule(artifact.data as Schedule);
    if(artifact.tool==='plan_route'){
      const route=artifact.data as VehicleRoute;
      routes=[...routes.filter(item=>item.vehicle!==route.vehicle),route];renderRoutes();
    }
  }
  notice(`Dispatcher: ${result.status}. ${result.calls.length} proposed tool call(s) recorded.`,result.status!=='Completed');
});});
document.querySelectorAll<HTMLButtonElement>('[data-prompt]').forEach(button=>button.addEventListener('click',()=>{
  $<HTMLTextAreaElement>('#dispatch-message').value=button.dataset.prompt!;$<HTMLTextAreaElement>('#dispatch-message').focus();
}));
async function loadExperiments():Promise<void> {
  try {
    const results=await request<{status:string;results:Record<string,unknown>[]}>('experiments');
    $('#experiment-content').innerHTML=results.status==='Not run'?'<div class="empty-state"><strong>No benchmark results recorded yet</strong><p>The reproducible evaluation compares rival search, CSP methods, exact and sampled risk, and C0/C1/C2 days.</p><code>python run_all.py</code></div>':`<p class="muted">${escape(results.status)}</p><pre>${escape(JSON.stringify(results.results,null,2))}</pre>`;
  }catch(error){notice(error instanceof Error?error.message:'Unable to load experiments.',true);}
}
$('#refresh-experiments').addEventListener('click',()=>void loadExperiments());

async function boot():Promise<void> {
  try {
    data=await request<Bootstrap>('bootstrap');ready=true;routes=data.routes;
    $('#team-stamp').textContent=data.team;$('#sidebar-instance').textContent=data.instance.id;
    $('#map-location').textContent=`${data.instance.id.toUpperCase()} · ${data.instance.size} × ${data.instance.size} GRID`;
    $('#metric-fleet').textContent=String(data.vehicles.length);$('#metric-fleet-detail').textContent=`${data.project.vehicle_capacity} parcels per load · capability checked`;
    $('#metric-risk').textContent=`${(data.delay_probability*100).toFixed(1)}%`;
    $('#connection-text').textContent='Control tower online';
    $('#model-badge').textContent=data.dispatcher.configured?'OPENAI CONFIGURED':'API KEY REQUIRED';
    $('#stop-checkboxes').innerHTML=data.instance.stops.map((_,i)=>`<label><input type="checkbox" value="${i+1}" checked>Stop ${i+1}</label>`).join('');
    $('#disruption-list').innerHTML=data.project.disruptions.map(event=>`<div class="event-item"><span class="event-slot">SLOT ${event.slot}</span><div><strong>${escape(event.type.replaceAll('_',' '))}</strong><p>${event.type==='rush_parcel'?`${event.target} urgent parcels join the queue`:event.type==='vehicle_breakdown'?`Vehicle V${event.target+1} becomes unavailable`:`Depot offline for ${event.target} slot(s)`}</p></div></div>`).join('');
    renderSchedule(data.schedule);renderRisk();
    try {
      scene=new CityScene($('#city-canvas'));scene.load(data);
      scene.onCell=(point,terrain,risk)=>{const names=['Road','Grass','Mud','Ford'];const node=$('#cell-tooltip');node.hidden=false;node.textContent=`Row ${point[0]}, column ${point[1]} · ${terrain<0?'Blocked':names[terrain]}${terrain<0?'':` · P(delay) ${(risk*100).toFixed(1)}%`}`;};
      $('#map-loading').hidden=true;renderRoutes();
    } catch(error) {
      $('#map-loading').innerHTML='<strong>3D rendering is unavailable in this browser</strong><p>Enable WebGL to view the city. The planner, schedule, risk and dispatcher panels remain usable.</p>';
      notice(error instanceof Error?`3D renderer: ${error.message}`:'Unable to initialize the 3D renderer.',true);
    }
    if(data.schedule.status!=='Solved')notice(`The initial schedule is partial: ${data.schedule.status}. Inspect the Fleet view for actual assignments.`,true);
  } catch(error) {
    $('#connection-text').textContent='Backend unavailable';$('#connection-dot').style.background='#d99874';
    $('#map-loading').innerHTML='<strong>Waiting for the control tower</strong><p>Start the project server, then refresh this page.</p>';
    notice(error instanceof Error?error.message:'Unable to connect to the backend.',true);
  }
}
void boot();


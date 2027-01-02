'use strict';
const dates=[]; // data/index.json's snapshots, its default first (init)
// All benches last, after the five benches (Ümit #11580). Graphs, questions on charts from university theses, before
// Backgammon (Ümit #19226/#19227: named 'Graphs', not 'bench'); the thesis reading benchmark's four domains after
// Toolbench (Ümit #19126, logic #19128): Coding (data domain 'programming'), Medicine, Law, Finance.
// Overall Intelligence first, in place of All benches: one score per model, no experiment menu (Ümit #21204/#21206)
// One Languages tab (Ümit #27938): the national exams' English, French and German questions (Ümit #21225/#21236) are
// shown inside Reading & Grammar, menu grouped English, French, German, Turkish. The snapshots keep their own section
// 'Language exams' (record ids and History unchanged); languageRow moves them on load, and old links follow.
const examSection='Language exams';
// Likewise the first experiment of the four field tabs carries the field's name, "Law reading" (Ümit #42054): the snapshots
// keep 'Thesis reading', the rows are renamed on load, and old links follow.
const fieldTrack=(section,track)=>track==='Thesis reading'&&thesisSections.includes(section)?section+' reading':track;
const languageRow=r=>{if(r.section===examSection){r.examTrack=true;r.section='Reading & Grammar'}r.track=fieldTrack(r.section,r.track);return r};
const sections=['Overall Intelligence','Reading & Grammar','Logic & Math','Graphs','Backgammon','Answer Check','Toolbench','BugBench','Coding','Medicine','Law','Finance','Science','Logic','Maths','Geometry',"Humanity's First Exam"];
const thesisSections=['Coding','Medicine','Law','Finance'];
const pages=['','decision-models/','logic/','','backgammon/','grading/','tool-calling/','','','','','','science/results.json','logic/logic/','logic/math/','science/results.json','science/results.json'];
const initialTracks=['Overall Intelligence','English Reading','Logic','Main set','Risk judgement ranking','Grading','Candidate setups','Big models','Coding reading','Medicine reading','Law reading','Finance reading','Physics','Logic','Math','Geometry',"Humanity's First Exam (text)"];
const subjectTabs=['Logic','Maths','Geometry',"Humanity's First Exam"];
const hasSubjectSplit=()=>data.get(s.snapshot)?.some(r=>r.indexDefinition==='reading-thesis-finance-c');
const hasBugs=()=>data.get(s.snapshot)?.some(r=>r.section==='BugBench'); // since 29 Dec 2026 (Ümit #48651)
function visibleBenches(){
 const names=hasSubjectSplit()?sections.slice(0,-4).flatMap(x=>x==='Logic & Math'?subjectTabs.slice(0,3):x==='Science'?[x,subjectTabs[3]]:x):sections.slice(0,-4);
 return names.filter(x=>x!=='BugBench'||x===s.section||hasBugs()).map(name=>[name,sections.indexOf(name)]);
}
function scienceSubject(track){
 if(/^Humanity's First Exam/.test(track))return subjectTabs[3];
 if(/^(Maths\b|Advanced maths|Earlier set: maths)/i.test(track))return 'Maths';
 if(/^Geometry\b/.test(track))return 'Geometry';
 return /^Logic\b/.test(track)?'Logic':'Science';
}
function alignSubject(){
 if(hasSubjectSplit()){
  if(s.section==='Science'){
   s.section=scienceSubject(s.track);
   if(s.track==='Logic')s.track='Logic (50 problems)';
  }
  else if(s.section==='Logic & Math')s.section=/^Math$|^Vision · Math ·/.test(s.track)?'Maths':'Logic';
 }else if(subjectTabs.includes(s.section)){
  s.section=['Logic','Maths'].includes(s.section)&&['Logic','Math'].includes(s.track)?'Logic & Math':'Science';
  if(s.track==='Logic (50 problems)')s.track='Logic';
 }
}
// sections opened before their scores (no rows yet): one short line, the rest behind 'What this measures →' as on
// Tool Calling (Ümit #19253: no long text)
const thesisNote='Multiple-choice questions answered from passages of graduate theses (82 doctoral and 18 master\u2019s theses across the four domains; 98 passages translated from Turkish to English and checked, 2 written in English). This domain has 25 thesis passages and 150 candidate questions (three author banks of 50).';
const pendingSections={...Object.fromEntries(thesisSections.map(t=>[t,['Runs start once the question banks pass their final checks.',thesisNote]])),
 Graphs:['Scores appear once the answer keys have been checked.','Questions about charts from 1,620 university PhD theses. The model sees one chart and answers in English; a number counts as right within a small tolerance. Main set: 6,408 questions on 2,945 charts. Hard set: 515 questions on 428 charts.']};
const sourceViews=new Map(), guides=new Map();
const data=new Map(), records=new Map(), commits=new Map();
const originSite='https://zekiworks.github.io/analysis/';
const repo='https://github.com/zekiworks/analysis/blob/';
const storeName='hilde.research.atlas.v1';
const $=s=>document.querySelector(s);
const safe=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
// a bar in the model's own brand colour, the one its logo uses (the exporter's shared logo/colour mapping), so a model
// keeps its colour across ranks, filters and benches; no colour on record: the neutral bar (Ümit #23138/#23140, zeki #23141)
// a near-black colour (Liquid's #111) gets a thin grey edge, so its bar still shows on the dark theme's track
// models of one maker share its colour (Astra and Sol, Liquid's d1 line): each keeps that colour and, after the first by
// name, gets a stripe pattern of its own, fixed by its place in the maker's alphabetical list of every loaded record, so
// it does not change with rank or filters (zeki #23146)
const stripeCache={size:-1,map:new Map()};
const stripeOf=r=>{if(stripeCache.size!==records.size){const groups=new Map();for(const x of records.values())if(/^#[0-9a-f]{6}$/i.test(x.color||''))(groups.get(x.color.toLowerCase())||groups.set(x.color.toLowerCase(),new Set()).get(x.color.toLowerCase())).add(x.name);stripeCache.map=new Map();for(const [c,names] of groups)[...names].sort().forEach((n,i)=>stripeCache.map.set(c+'|'+n,i%4));stripeCache.size=records.size}return stripeCache.map.get((r.color||'').toLowerCase()+'|'+r.name)||0};
const STRIPES=['','repeating-linear-gradient(45deg,transparent 0 5px,rgba(255,255,255,.55) 5px 7px)','repeating-linear-gradient(-45deg,transparent 0 5px,rgba(255,255,255,.55) 5px 7px)','repeating-linear-gradient(90deg,transparent 0 6px,rgba(255,255,255,.55) 6px 8px)'];
const barColor=r=>{const c=r.color||'';if(!/^#[0-9a-f]{6}$/i.test(c))return '';const n=parseInt(c.slice(1),16),lum=(0.2126*(n>>16)+0.7152*((n>>8)&255)+0.0722*(n&255))/255,st=STRIPES[stripeOf(r)];return 'background:'+c+';'+(st?'background-image:'+st+';':'')+(lum<0.15?'box-shadow:inset 0 0 0 1px #8a898a;':'')};
const MAKER_MARKS=new Set(['fi-bison','fi-koa','fi-sqwish']);
const fmtNum=(x,n=1,fixed=false)=>Number(x).toLocaleString(s.ui==='tr'?'tr-TR':'en-US',{maximumFractionDigits:n,minimumFractionDigits:fixed?n:0});
const timed=/^(\d{4}-\d{2}-\d{2})T(\d{2})(\d{2})(\d{2})?Z$/; // to the second where two commits share a minute
// short: the snapshot box, where Turkish's long month names ('14 Aralık 2026') don't fit (Ümit #30875): '14 Ara 2026'
const dateLabel=(v,short)=>timed.test(v||'')?(m=>new Intl.DateTimeFormat(s.ui==='tr'?'tr-TR':'en-GB',{day:'numeric',month:s.ui==='tr'&&!short?'long':'short',year:'numeric',timeZone:'UTC'}).format(new Date(m[1]+'T12:00:00Z'))+' · '+m[2]+':'+m[3]+(m[4]?':'+m[4]:'')+' UTC')(timed.exec(v)):v==='2026-11-15'?(s.ui==='tr'?'15 Kasım 2026 · sabah':'15 Nov 2026 · morning'):dates.includes(v)?new Intl.DateTimeFormat(s.ui==='tr'?'tr-TR':'en-US',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(v+'T12:00:00Z')):v;
// a record's own date (run date, source update) as the header shows it (Ümit #31315: the header showed the snapshot's
// time, read as the run's): '12 Dec 2026 · 13:36 UTC', or the day alone where the source gives no time
const runDay=v=>{const m=/^(\d{4}-\d{2}-\d{2})(?:T(\d{2}):(\d{2}))?/.exec(v||'');return m?new Intl.DateTimeFormat(s.ui==='tr'?'tr-TR':'en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(m[1]+'T12:00:00Z'))+(m[2]?' · '+m[2]+':'+m[3]+' UTC':''):v};
const has=v=>v!==undefined&&v!==null&&v!=='';
const uniq=a=>Array.from(new Set(a));
const iconShapes={
 check:'<path d="m3 12 5 5L20 5"/><path d="M20 13v7H3V4h10"/>',
 tools:'<path d="M9 7 4 12l5 5m6-10 5 5-5 5"/>',
 book:'<path d="M3 5c3-1 6 0 9 2 3-2 6-3 9-2v14c-3-1-6 0-9 2-3-2-6-3-9-2zM12 7v14"/>',
 layers:'<path d="m12 3 10 5-10 5L2 8zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
 geometry:'<path d="m3 19 8-15 9 15zM7.5 11h8M11 4l2 15"/><circle cx="18" cy="8" r="3"/>',
 board:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18M5 5l2 7 2-7M15 19l2-7 2 7"/>',
 library:'<path d="M3 4h3v16H3zM9 4h3v16H9zM15 5l3-1 4 15-3 1z"/>',
 filters:'<path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h2m4 0h12"/><circle cx="10" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="7" cy="18" r="2"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
 arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',link:'<path d="m10 14 4-4M8 16l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 12a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-1 1" transform="translate(1 0) scale(.91)"/>',
 table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 9v11"/>',
 chart:'<path d="M4 3v17h17M8 15v-5m5 5V5m5 10V8"/>',external:'<path d="M13 3h8v8m-1-7-10 10M9 5H4v15h15v-5"/>',
 close:'<path d="m5 5 14 14M19 5 5 19"/>',right:'<path d="m9 5 7 7-7 7"/>',left:'<path d="m15 5-7 7 7 7"/>',
 compare:'<rect x="2" y="5" width="8" height="14" rx="1"/><rect x="14" y="5" width="8" height="14" rx="1"/>',
 copy:'<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v1"/>',down:'<path d="m6 9 6 6 6-6"/>',eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>'
};
function ic(name){return '<svg class="icon" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">'+(iconShapes[name]||'')+'</svg>'}
function renderField(title,key,values,allLabel){
 const list=allLabel?['',...values]:values;
 return '<label class="field"><span class="fieldTitle">'+title+'</span><select data-filter="'+key+'">'+list.map(v=>'<option value="'+safe(v)+'" '+(s[key]===v?'selected':'')+'>'+safe(v?(key==='snapshot'?dateLabel(v,true):v):allLabel)+'</option>').join('')+'</select></label>';
}
const SPEED_PLACES=[["newyork", "New York area"], ["sanfrancisco", "San Francisco area"], ["saopaulo", "São Paulo"], ["london", "London"], ["paris", "Paris"], ["frankfurt", "Frankfurt"], ["zurich", "Zurich"], ["istanbul", "Istanbul"], ["johannesburg", "Johannesburg"], ["mumbai", "Mumbai"], ["singapore", "Singapore"], ["tokyo", "Tokyo"], ["sydney", "Sydney"], ["iowa", "Iowa"], ["virginia", "Virginia"]];
function blank(){return {ui:'en',section:sections[0],panel:'Results',track:'V3.1 · All parts',model:'',models:'all',size:'all',language:'',mode:'',status:'',snapshot:dates[0],view:'results',layout:'table',sort:'',from:'',page:1,ids:[],detail:'',pa:'',dd:'',ds:'',dp:1,dr:'all',dc:'all',db:'all',dk:'all'}}
const legacyLabels={"T\u00fcrk\u00e7e \u00b7 Genel":"Turkish Reading & Grammar","Metin":"Text","Yay\u0131mlanm\u0131\u015f":"Published","T\u00fcrk\u00e7e":"Turkish","T\u00fcrk\u00e7e \u00b7 Okuma":"Turkish Reading","T\u00fcrk\u00e7e \u00b7 Dil bilgisi":"Turkish Grammar","English reading":"English Reading","\u0130ngilizce":"English","Bilmiyorum \u00b7 T\u00fcrk\u00e7e":"Turkish abstention option","Se\u00e7enek dili \u00b7 T\u00fcrk\u00e7e":"Turkish option wording","\u00c7al\u0131\u015ft\u0131r\u0131lmad\u0131":"Not run","I don\u2019t know \u00b7 English":"English abstention option","Sayfa deneyi \u00b7 Metin":"Page input \u00b7 Text","Sayfa deneyi \u00b7 Yaln\u0131z g\u00f6r\u00fcnt\u00fc":"Page input \u00b7 Image only","Yaln\u0131z g\u00f6r\u00fcnt\u00fc":"Image only","Sayfa deneyi \u00b7 Metin + g\u00f6r\u00fcnt\u00fc":"Page input \u00b7 Text and image","Metin + g\u00f6r\u00fcnt\u00fc":"Text and image","Sayfa deneyi \u00b7 D chandra-ocr-2":"Page input \u00b7 D chandra-ocr-2","OCR metni":"OCR text","Sayfa deneyi \u00b7 D dots-mocr":"Page input \u00b7 D dots-mocr","Sayfa deneyi \u00b7 D surya-ocr-2":"Page input \u00b7 D surya-ocr-2","Sayfa deneyi \u00b7 D unlimited-ocr-2":"Page input \u00b7 D unlimited-ocr-2","Sayfa deneyi \u00b7 \u00c7al\u0131\u015ft\u0131r\u0131lmad\u0131":"Page input \u00b7 Not run","G\u00f6rsel deney":"Board image experiment","Lig 1":"League 1","Belirtilmemi\u015f":"Unspecified","Lig 2":"League 2","Lig 3":"League 3","Ge\u00e7 kat\u0131l\u0131m \u00b7 Lig 3":"Late entry \u00b7 League 3","Ge\u00e7 kat\u0131l\u0131m \u00b7 Lig 1":"Late entry \u00b7 League 1","v1 pozisyonlar\u0131":"v1 position set","K\u0131sa test \u00b7 Part A":"Smoke test \u00b7 Part A","Nackgammon \u00b7 \u0130lk bak\u0131\u015f \u00b7 standard":"Nackgammon \u00b7 First look \u00b7 standard","Nackgammon \u00b7 \u0130lk bak\u0131\u015f \u00b7 nackgammon":"Nackgammon \u00b7 First look \u00b7 nackgammon","Nackgammon \u00b7 Son bak\u0131\u015f \u00b7 standard":"Nackgammon \u00b7 Final look \u00b7 standard","Nackgammon \u00b7 Son bak\u0131\u015f \u00b7 nackgammon":"Nackgammon \u00b7 Final look \u00b7 nackgammon","Nackgammon \u00b7 Ge\u00e7 kat\u0131l\u0131m \u00b7 \u0130lk bak\u0131\u015f \u00b7 standard":"Nackgammon \u00b7 Late entry \u00b7 First look \u00b7 standard","Nackgammon \u00b7 Ge\u00e7 kat\u0131l\u0131m \u00b7 \u0130lk bak\u0131\u015f \u00b7 nackgammon":"Nackgammon \u00b7 Late entry \u00b7 First look \u00b7 nackgammon","Nackgammon \u00b7 Ge\u00e7 kat\u0131l\u0131m \u00b7 Son bak\u0131\u015f \u00b7 standard":"Nackgammon \u00b7 Late entry \u00b7 Final look \u00b7 standard","Nackgammon \u00b7 Ge\u00e7 kat\u0131l\u0131m \u00b7 Son bak\u0131\u015f \u00b7 nackgammon":"Nackgammon \u00b7 Late entry \u00b7 Final look \u00b7 nackgammon","Analiz durumu":"Analysis status","Analiz bekliyor":"Analysis pending","\u00d6l\u00e7\u00fclmedi":"Not measured","Tahta g\u00f6r\u00fcnt\u00fcs\u00fc":"Board image","Birle\u015fik kaynak puan\u0131":"Published combined score","Karma":"Mixed","Kapsam eksik":"Incomplete coverage","Web grounding \u00b7 turkish":"Web grounding \u00b7 Turkish","Web grounding \u00b7 english":"Web grounding \u00b7 English","Engellendi":"Blocked","Sayfa tekrar\u0131 \u00b7 B":"Page repeat \u00b7 B","Sayfa tekrar\u0131 \u00b7 C":"Page repeat \u00b7 C"};
function fromURL(){
 let params=new URLSearchParams(location.search);
 // The plain address always opens Overall Intelligence on its newest edition and snapshot, whatever was looked at last
 // (Ümit #42054/#42056); only the language and the picked rows of the last visit stay. A shared link keeps its own view.
 if(!params.size){try{const last=new URLSearchParams(localStorage.getItem(storeName)||'');for(const k of [...last.keys()])if(!['ui','pick'].includes(k))last.delete(k);params=last}catch{}}
 const st=blank();
 if(!location.search&&!params.has('ui')){try{st.ui=localStorage.getItem('hilde.language')||'en'}catch{}}
 for(const k of Object.keys(st))if(k!=='ids'&&params.has(k))st[k]=params.get(k);
 // A shared address restores its snapshot, experiment, filters and picks in a fresh browser (audit 30 Nov: a reopened
 // dated link showed the newest and lost its filters); the filters show as removable chips (filterChips).
 for(const key of ['track','pa'])st[key]=st[key].replace(/^2027 V1 · /,'V3.1 · '); // the edition's new name in an address, the data keep the old one
 for(const key of ['track','language','mode','status'])st[key]=legacyLabels[st[key]]||st[key];
 st.ids=uniq(params.getAll('pick').filter(x=>dates.includes(x.split(':')[0])&&/^[a-f\d]{14}$/.test(x.split(':')[1]||'')));
 if(st.ui!=='tr')st.ui='en';
 if(st.section===examSection)st.section='Reading & Grammar';  // links from before the one Languages tab
 st.track=fieldTrack(st.section,st.track);
 st.track={"Open models from 8B to 15B": "Open models from 8B to 15B · All six tests", "Open models from 8B to 15B text only": "Open models from 8B to 15B · Text only"}[st.track]||st.track; // short addresses
 if(/^V3(\.1)? · Finance C\b/.test(st.pa))st.pa=st.pa.replace('Finance C','Bookkeeping'); // links from before the test's new name (Ümit #49102)
 if(st.pa.startsWith('V3.1 · Bookkeeping by case type'))st.pa='V3.1 · Bookkeeping: right answers by case type'; // the section had only two models before (Ümit #49189)
 if(!sections.includes(st.section))st.section=sections[0];
 if(!dates.includes(st.snapshot))st.snapshot=dates[0];
 if(!['results','compare','drafts'].includes(st.view))st.view='results';
 if(!['chart','table','metrics','resources'].includes(st.layout))st.layout='table';
 if(!SPEED_PLACES.some(p=>p[0]===st.from))st.from='';
 if(!['','cost','latency','mileage','full'].includes(st.sort)||st.section==='Overall Intelligence'&&st.layout!=='resources'&&['cost','latency'].includes(st.sort))st.sort='';
 st.page=Math.max(1,parseInt(st.page,10)||1);st.dp=Math.max(1,parseInt(st.dp,10)||1);return st
}
let s=fromURL();
let leftTrack=null; // the experiment that was open when the reader left Results for another page of the same tab: Results opens it again
const trackBefore=()=>{const t=leftTrack?.section===s.section&&leftTrack.snapshot===s.snapshot?leftTrack.track:'';leftTrack=null;return t};
function serialize(){
 // The snapshot only when it is not the newest: an address the page wrote for the newest must not pin it once a newer
 // one is out (Ümit #11706 reopened a 14:04 address at 17:22 and saw old rows); a chosen older one stays in the link.
 const p=new URLSearchParams({v:'2',ui:s.ui});
 if(s.snapshot&&s.snapshot!==dates[0])p.set('snapshot',s.snapshot);
 for(const key of Object.keys(blank()))if(key!=='ids'&&s[key]!==''&&s[key]!==blank()[key]&&(isDecisionPanel()||!decKeys.includes(key)))p.set(key,key==='track'||key==='pa'?s[key].replace(/^V3\.1 · /,'2027 V1 · '):s[key]);
 for(const id of s.ids)p.append('pick',id);
 return p.toString();
}
function persist(push=false){
 const q=serialize();
 // a decision's #d<id> stays in the address until the reader moves on (Every decision)
 if(location.search!=='?'+q)history[push?'pushState':'replaceState'](null,'',location.pathname+'?'+q+(!push&&isDecisionPanel()?location.hash:''));
 try{localStorage.setItem(storeName,q)}catch{}
}
const closeModal=()=>{if($('#modal').open)$('#modal').close()};
function toast(message){const t=$('#toast');t.textContent=s.ui==='tr'?HildeI18n.translate(message):message;t.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.hidden=true,2400)}
function ext(href,label){return '<a href="'+safe(href)+'" target="_blank" rel="noopener noreferrer">'+safe(label)+' '+ic('external')+'</a>'}
function snap(r){return r.id.split(':')[0]}
// every snapshot's commit comes from data/index.json at start (init), so no link waits for a snapshot file (audit 30 Nov:
// 411 of 412 revision links ended in /tree/undefined)
const v2Snapshots=new Map();
function fileURL(r,path=r.file){
 if(v3Edition(path))return new URL(path,location.href).href;
 const v2=v2Snapshots.get(snap(r));
 if(v2&&path==='overall-intelligence/index-v2.json')return new URL(v2.scores,location.href).href;
 return repo+commits.get(snap(r))+'/'+path
}
function revisionURL(day){return 'https://github.com/zekiworks/analysis/tree/'+commits.get(day)}
// a bench with the Atlas's own Method tab (Graphs, Science, the thesis domains) links there, not to the Atlas home page
// or a raw JSON file (audit 30 Nov)
function benchPage(section){return ownMethods[section]?location.pathname+'?v=2&ui='+s.ui+'&section='+encodeURIComponent(section)+'&panel=Method':originSite+pages[sections.indexOf(section)]}
function sourcePage(r){return ownMethods[r.section]?benchPage(r.section)+'&snapshot='+encodeURIComponent(snap(r)):originSite+(r.page||pages[sections.indexOf(r.section)])}
const consoleURL='https://hilde-benchmark-atlas.richbud5.chatgpt.site/?view=console';
// the entrance line under the title: the public data index and the snapshot file shown, and the research console
function entryLinks(){
 // the 9 Dec version for readers of the pinned thread, in place of the results page's notice (Ümit #30768)
 const dot='<span class="entryDot" aria-hidden="true">·</span>';
 const launch=s.section==='Overall Intelligence'?'<a href="?v=2&amp;ui='+safe(s.ui)+'&amp;snapshot=2026-12-17T1530Z&amp;section=Overall%20Intelligence">17 Dec launch</a>'+dot:'';
 return '<a href="data/index.json" target="_blank" rel="noopener">Data</a>'+(s.snapshot?' <span class="entrySub">(<a href="data/'+safe(s.snapshot)+'.json" target="_blank" rel="noopener">this snapshot</a>)</span>':'')+dot+launch+'<a href="?snapshot=2026-12-09T1203Z&amp;section=Overall%20Intelligence">9 Dec version</a>'+dot+ext(consoleURL,'Research console');
}
function renderNav(){
 document.querySelectorAll('[data-view]').forEach(b=>{b.classList.toggle('active',b.dataset.view===s.view);b.setAttribute('aria-pressed',b.dataset.view===s.view)});
 document.querySelectorAll('.navCount').forEach(n=>n.textContent=s.ids.length||'');
 $('#atlasHome').setAttribute('href','?v=2&ui='+s.ui);
 $('#entryLinks').innerHTML=entryLinks();
 // a phone shows four bench tabs at a time: a labelled menu of all twelve above them (audit 30 Nov)
 const benches=visibleBenches();
 $('#benchPick').innerHTML='<label><span>Choose benchmark</span><select data-bench>'+benches.map(([name,index])=>'<option value="'+index+'"'+(name===s.section?' selected':'')+'>'+safe(name)+'</option>').join('')+'</select></label>';
 $('#sectionTabs').innerHTML=benches.map(([name,index])=>{
  const selected=name===s.section;
  return '<button type="button" class="sectionTab" data-section="'+index+'" aria-pressed="'+selected+'">'+safe(name)+'</button>';
 }).join('');
 // on a phone the tabs are one sideways row (Ümit #16331): keep the chosen bench in view
 const nav=$('#sectionTabs'),on=nav.querySelector('[aria-pressed=true]');
 if(on&&nav.scrollWidth>nav.clientWidth){nav.scrollLeft=Math.max(0,on.offsetLeft-nav.offsetLeft-(nav.clientWidth-on.offsetWidth)/2);nav.classList.toggle('atEnd',nav.scrollLeft+nav.clientWidth>=nav.scrollWidth-2)}
}
function filtered(){
 const base=(data.get(s.snapshot)||[]).filter(r=>r.section===s.section&&inPanel(r));
 const q=s.model.trim().toLocaleLowerCase('en-US');
 const rows=base.filter(r=>(s.models==='all'||(r.modelType||'unclassified')===s.models)&&(s.size==='all'||(r.modelClass||'unclassified')===s.size)&&(!s.language||r.lang===s.language)&&(!s.mode||r.mode===s.mode)&&(!s.status||r.status===s.status)&&(!q||[r.name,r.tag,r.setup,r.ref].join(' ').toLocaleLowerCase('en-US').includes(q)));
 const tracks=uniq(base.map(r=>r.track));
 const first=firstTrack(sections.indexOf(s.section)),chosen=tracks.includes(s.track)?s.track:tracks.includes(first)?first:tracks[0]||'';
 // the index's main view opens on its scored rows; incomplete entries wait behind "Show incomplete" (Ümit #30359)
 const inTrack=rows.filter(r=>r.track===chosen);
 const hideIncomplete=s.section==='Overall Intelligence'&&chosen==='Overall Intelligence'&&!s.showIncomplete;
 const incomplete=s.section==='Overall Intelligence'&&chosen==='Overall Intelligence'?inTrack.filter(r=>r.status!=='Published').length:0;
 // every other tab opens on the 13 index decision models; the other decision models wait behind "Show other decision
 // models" (Ümit #30463 item 2); chat rows stay as the model-type filter has them
 const others=s.section!=='Overall Intelligence'&&inTrack.some(r=>r.indexModel)?inTrack.filter(r=>r.modelType==='decision'&&!r.indexModel).length:0;
 const shown=(hideIncomplete?inTrack.filter(r=>r.status==='Published'):inTrack).filter(r=>!others||s.showOthers||r.modelType!=='decision'||r.indexModel);
 return {base,tracks,chosen,rows:shown,total:rows.length,incomplete,others}
}
const typeTitles={all:'All models',decision:'Decision models',chat:'Chat models',program:'Programs',model:'Bare models',agent:'Agents',unclassified:'Unclassified'};
const sizeTitles={all:'All classes',tiny:'Tiny',small:'Small',medium:'Medium',large:'Large',efficient:'Efficient',workhorse:'Workhorse',flagship:'Flagship',undisclosed:'Undisclosed',unverified:'Unverified',unclassified:'Unclassified'};
const titles=(t,v)=>t[v]||v;
function cohortTabs(f){
 function line(field,label,titles,values){
  return '<div class="cohortTabs" role="group" aria-label="'+label+'">'+values.map(v=>'<button data-cohort="'+field+'" data-value="'+v+'" aria-pressed="'+(s[field]===v)+'" class="'+(s[field]===v?'on':'')+'">'+safe(titles[v]||v)+'</button>').join('')+'</div>';
 }
 // a thesis domain and Graphs offer Chat models and Decision models before any of their runs are in (Ümit #19126, #19228)
 const types=Object.keys(typeTitles).filter(v=>v==='all'||v===s.models||pendingSections[s.section]&&['chat','decision'].includes(v)||f.base.some(r=>(r.modelType||'unclassified')===v));
 const available=f.base.filter(r=>s.models==='all'||(r.modelType||'unclassified')===s.models);
 const sizes=Object.keys(sizeTitles).filter(v=>v==='all'||v===s.size||['tiny','small','medium','large','efficient','workhorse','flagship','undisclosed'].includes(v)||available.some(r=>(r.modelClass||'unclassified')===v));
 // Model type first, as buttons on their own line, the size classes under it (Ümit #18991: choose Chat models or
 // Decision models, then see that kind's Tiny/Small/Medium/...); both rows scroll sideways on a phone. Replaces the
 // one-line type menu of #16227. A section with one model type shows only the size line.
 const typeLine=types.filter(v=>v!=='all').length>1?'<div class="cohortLine"><span class="fieldTitle">Model type</span>'+line('models','Model type',typeTitles,types)+'</div>':'';
 // on a phone the two rows fold behind one Filters button (filterToggle) beside the experiment menu, so the first row of
 // results comes higher (audit 30 Nov); wider screens always show them, the menu under them
 return '<div class="cohorts">'+typeLine+'<div class="cohortLine"><span class="fieldTitle">Model class</span>'+line('size','Model class',sizeTitles,sizes)+'</div></div>';
}
function filterToggle(){
 const chosen=[s.models!=='all'?titles(typeTitles,s.models):'',s.size!=='all'?titles(sizeTitles,s.size):''].filter(Boolean);
 return '<button class="outline filterToggle" data-act="filters" aria-expanded="'+filtersOpen+'">'+ic('filters')+'<span>Filters</span>'+chosen.map(v=>'<span class="filterOn">'+safe(v)+'</span>').join('')+ic('down')+'</button>';
}
let filtersOpen=false;
// a shared address's model search, language, input condition and run status, each removable (audit 30 Nov)
const filterNames={model:'Model search',language:'Language',mode:'Input condition',status:'Run status'};
function filterChips(){
 const on=Object.keys(filterNames).filter(k=>s[k]);
 if(!on.length)return '';
 return '<div class="filterChips" role="group" aria-label="Active filters">'+on.map(k=>'<button class="chip" data-clear="'+k+'" title="Remove filter"><span class="sr">Remove filter</span><span>'+filterNames[k]+'</span> <strong'+(k==='model'?' data-verbatim':'')+'>'+safe(s[k])+'</strong>'+ic('close')+'</button>').join('')+(on.length>1?'<button class="textLink" data-clear="all">Clear all</button>':'')+'</div>';
}
function inPanel(r){
 if(s.panel==='Learning')return r.track.startsWith('Learning ·');
 if(s.panel==='Learning pilot')return r.track.startsWith('Learning pilot ·');
 if(s.panel==='Vision')return /^(Vision ·|Page input ·|Page repeat ·|Board image)/.test(r.track);
 if(s.panel==='Nackgammon')return r.track.startsWith('Nackgammon');
 if(s.panel==='Close choices')return r.track.startsWith('Close choices');
 return true;
}
function pageMap(){return guides.get(s.snapshot)?.[s.section]||{}}
function panelNames(){
 const names=Object.keys(sourceViews.get(s.snapshot)?.[s.section]||{});
 if(s.section==='Backgammon'){
  for(const v of ['Learning pilot','Clear risk','Close choices','Nackgammon','Disagreements','Phases','Compare plays','Leagues','Matches'])if(pageMap()[v]||(v==='Close choices'&&(data.get(s.snapshot)||[]).some(r=>r.track.startsWith('Close choices'))))names.push(v);
 }
 // a bench without a published method page gets the Atlas's own Method tab (Ümit #19853)
 if(ownMethods[s.section]&&!names.includes('Method'))names.push('Method');
 return ['Results',...new Set(names)];
}
function isRecordPanel(){return ['Results','Vision','Learning','Learning pilot','Close choices','Nackgammon'].includes(s.panel)}
function publicationTabs(){
 const primary=['Results','Vision','Learning','Learning pilot','Decisions','Questions','Highlights','Experiments','About','Methodology','Preparation','Method'];
 const names=panelNames();
 const buttons=items=>items.map(label=>'<button class="'+(s.panel===label?'on':'')+'" aria-pressed="'+(s.panel===label)+'" data-panel="'+safe(label)+'">'+safe(label)+'</button>').join('');
 const main=names.filter(v=>primary.includes(v)),more=names.filter(v=>!primary.includes(v));
 return '<nav class="publicationTabs" aria-label="'+safe(s.section)+' sections">'+buttons(main)+(more.length?'<details class="moreTabs" '+(more.includes(s.panel)?'open':'')+'><summary>More sections</summary><div>'+buttons(more)+'</div></details>':'')+'</nav>';
}
// Old pages read again by the exporter (data/pages/, Ümit #16874 'no loss of information'): loaded when a panel opens;
// a section's contents are drawn when it is opened, so a page of thousands of blocks stays light on a phone
const pageFiles=new Map();
function pageFile(name){
 if(!pageFiles.has(name))pageFiles.set(name,fetch('data/'+name).then(r=>{if(!r.ok)throw Error(name);return r.json()}).catch(()=>({groups:[],error:true})).then(p=>{pageFiles.set(name,p);if(s.view==='results'&&pageMap()[s.panel]?.page===name)render();return p}));
 const p=pageFiles.get(name);return p instanceof Promise?null:p;
}
function pageBlocks(blocks){
 let out='',list=[];
 const end=()=>{if(list.length){out+='<ul>'+list.map(t=>'<li>'+safe(t)+'</li>').join('')+'</ul>';list=[]}};
 for(const b of blocks){
  if('li' in b){list.push(b.li);continue}
  end();
  if('h' in b)out+='<h3 class="pageHead">'+safe(b.h)+'</h3>';
  else if('pre' in b)out+='<pre class="pagePre">'+safe(b.pre)+'</pre>';
  else if('table' in b){const t=b.table;out+='<div class="tableScroll"><table class="pageTable">'+(t.caption?'<caption>'+safe(t.caption)+'</caption>':'')+(t.head.length?'<thead>'+t.head.map(r=>'<tr>'+r.map(c=>'<th scope="col">'+safe(c)+'</th>').join('')+'</tr>').join('')+'</thead>':'')+'<tbody>'+t.rows.map(r=>'<tr>'+r.map(c=>'<td>'+safe(c)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'}
  else out+='<p>'+safe(b.p)+'</p>';
 }
 end();return out;
}
function pageGroup(g,internal){
 const inside=url=>{const [base,hash='']=url.split('#');return internal.has(url)?[internal.get(url),'']:internal.has(base)?[internal.get(base),hash]:null};
 const items=g.links.map(([text,url])=>{const to=inside(url);return to?'<button class="textLink" data-panel="'+safe(to[0])+'"'+(to[1]?' data-anchor="'+safe(to[1])+'"':'')+'>'+safe(text)+'</button>':ext(url,text)}).join('');
 return (g.blocks?pageBlocks(g.blocks):g.text.map(t=>'<p>'+safe(t)+'</p>').join(''))+(items?'<div class="guideLinks">'+items+'</div>':'');
}
document.addEventListener('toggle',e=>{
 const d=e.target;if(!(d instanceof HTMLDetailsElement)||!d.open||!d.dataset.pageGroup||d.dataset.drawn)return;
 const res=pageMap()[s.panel],p=res?.page&&pageFile(res.page),g=p?.groups[+d.dataset.pageGroup];if(!g)return;
 d.dataset.drawn='1';d.querySelector('.pageGroupBody').innerHTML=pageGroup(g,new Map(Object.entries(pageMap()).map(([k,v])=>[v.url,k])));
 if(s.ui==='tr')HildeI18n.localize(d,s.ui);
},true);
// a setup's own old page (models/<id>/), read in by the exporter, in its row's details (Ümit #16874)
function modelPageBox(r){return r.modelPage?'<details class="guideItem modelPageBox" data-model-page="'+safe(r.modelPage)+'"><summary>Setup page</summary><div class="pageGroupBody" data-verbatim lang="en"><p class="sourceNote">Loading…</p></div></details>':''}
document.addEventListener('toggle',async e=>{
 const d=e.target;if(!(d instanceof HTMLDetailsElement)||!d.open||!d.dataset.modelPage||d.dataset.drawn)return;
 d.dataset.drawn='1';pageFile(d.dataset.modelPage);const p=await pageFiles.get(d.dataset.modelPage),internal=new Map(Object.entries(pageMap()).map(([k,v])=>[v.url,k]));
 d.querySelector('.pageGroupBody').innerHTML=p.error?'<p class="sourceNote">This page could not be loaded.</p>':p.groups.map(g=>(g.title?'<h3 class="pageHead">'+safe(g.title)+'</h3>':'')+pageGroup(g,internal)).join('');
 if(s.ui==='tr')HildeI18n.localize(d,s.ui);
},true);
// a link to an old page's #id (s.pa) opens the section holding it and scrolls there once (jevgammon #16944)
let anchorShown='';
function showAnchor(){
 const key=s.section+'|'+s.panel+'|'+s.pa,t=s.pa&&document.querySelector('details[data-anchor-target]');
 if(!t||anchorShown===key)return;anchorShown=key;t.scrollIntoView({block:'start'});
}
function reader(){
 const resource=pageMap()[s.panel], url=resource?.url||sourceViews.get(s.snapshot)?.[s.section]?.[s.panel];
 if(!url)return s.panel==='Method'&&ownMethods[s.section]?ownMethodArticle():'';
 const links=ext(url,'Open published page')+(resource?.file?ext(repo+commits.get(s.snapshot)+'/'+resource.file,'Source data'):'');
 const page=resource?.page?pageFile(resource.page):null;
 const groups=(page?page.groups:resource?.groups||[]).filter(g=>g.title||(g.blocks||g.text).length||g.links.length);
 const internal=new Map(Object.entries(pageMap()).map(([k,v])=>[v.url,k]));
 const target=s.pa&&page?.anchors?.[s.pa];
 const body=resource?.page&&!page?'<p class="sourceNote">Loading…</p>':page?.error?'<p class="sourceNote">This page could not be loaded.</p>':groups.map((g,i)=>{
  const first=target===undefined||target===''||target===null?i===0:i===target;
  if(!g.title)return pageGroup(g,internal);
  return page?'<details class="guideItem" data-page-group="'+i+'" '+(first?'open data-drawn="1"':'')+(first&&s.pa&&i===target?' data-anchor-target':'')+'><summary>'+safe(g.title)+'</summary><div class="pageGroupBody">'+(first?pageGroup(g,internal):'')+'</div></details>':'<details class="guideItem" '+(first?'open':'')+'><summary>'+safe(g.title)+'</summary>'+pageGroup(g,internal)+'</details>';
 }).join('');
 // Overall Intelligence's page views (Models by size, Tiny models, Without a GPU; Ümit #30798/#30857) hold wide tables:
 // headers wrap and model names keep one line (styles.css .sizePages)
 return '<article class="panel guide'+(s.section==='Overall Intelligence'?' sizePages':'')+(s.panel==='Without a GPU'?' cpuTables':'')+'"><div class="eyelabel">'+safe(s.section)+' · '+safe(dateLabel(s.snapshot))+'</div><h2>'+safe(resource?.title||s.panel)+'</h2><div class="guideLinks">'+links+'</div>'+(s.ui==='tr'?'<p class="sourceNote">Yayımlanmış kaynaktan alıntılar İngilizcedir.</p>':'')+'<div data-verbatim lang="en">'+body+'</div>'+(['Method','Methodology'].includes(s.panel)&&methodExtras[s.section]?methodGroups(methodExtras[s.section]):'')+'</article>';
}
// Toolbench's first results were labelled a pilot; the bench is no longer called one, in any snapshot (Ümit #11253).
// Graphs' experiments carry their number of questions (Ümit #19865)
// All benches' indexes are named by what they cover, from each index's own method (audit 30 Nov); Answer Check's Grading
// names its three labels (audit 30 Nov; every snapshot with Grading has the 2,069 pairs)
function trackLabel(t){if(hasV2Index()&&t==="V2 · Text parts only")return "V2 with tools · Text parts only";if(hasV2Index()&&t==="Overall Intelligence")return "V2 with tools · All parts";return {'Pilot results':'Our bench','Results':'Our bench','Tool choice (decision models)':'Tool choice','Finance choice A: which tool first':'Finance A: first tool','Finance choice B: step by step':'Finance B: step by step','Finance choice C: harder step by step':'Finance C: harder','Risk judgement ranking':'Risk judgement','Main set':'Main set (6,408 questions)','Main set, sample of 1,000':'Main set sample (1,000 questions)','Hard set':'Hard set (515 questions)','Chat Combined Index v1':'Chat Combined Index v1: 5 benches, chat setups','Combined':'Combined: Turkish Reading & Grammar + Logic & Math + Backgammon','Decision Index':'Decision Index: English Reading, Logic, Math, Answer Check','Grading':'Grading: label 2,069 answer pairs (stated / conflicting / no answer)'}[t]||t}
// Science: what each experiment is (Ümit #16331: 'exact answers must explain what they are'), shown on its Method tab
 const sciAbout={'Maths':'50 university maths problems, five options; every number changed from the source book, the answer computed again.',
  'Physics':'50 university physics problems, five options; every number changed from the source book, the answer computed again.',
  'Advanced maths':'32 advanced maths questions (the first stage of a national maths olympiad, 2026), five options.',
  'Maths: write the number, no options':'The same 50 maths problems without options: the model writes the number, counted right within 0.1% (or rounded as the question asks).',
  'Physics: write the number, no options':'The same 50 physics problems without options: the model writes the number, counted right within 0.1% (or rounded as the question asks).',
  'Maths: spot the broken questions':'The 50 maths problems plus copies with one number changed so that no option is right; option F says the question is flawed. Decision models are here too: choose Decision models under Model type.',
  'Physics: spot the broken questions':'The 50 physics problems plus copies with one number changed so that no option is right; option F says the question is flawed. Decision models are here too: choose Decision models under Model type.',
  'Earlier set: maths (25)':'The first 25 of the 50 maths problems, as asked before 24 November; kept for the models not asked the full 50 yet.',
  'Earlier set: physics (25)':'The first 25 of the 50 physics problems, as asked before 24 November; kept for the models not asked the full 50 yet.',
  'Earlier set: maths, write the number (25)':'The first 25 maths problems without options, as asked before 24 November.',
  'Earlier set: physics, write the number (25)':'The first 25 physics problems without options, as asked before 24 November.',
  'Earlier set: maths, broken questions':'The first 25 maths problems plus 21 broken copies, as asked before 24 November.',
  'Earlier set: physics, broken questions':'The first 25 physics problems plus 21 broken copies, as asked before 24 November.',
  'Chemistry':'50 chemistry problems from university chemistry exams and course notes and LYS question banks, five options; every number changed, the answer computed again.',
  'Biology':'50 biology problems that need a calculation (crosses, probabilities, Hardy–Weinberg, cell division, DNA counts), five options; every number changed, the answer computed again.',
  'Geometry':'50 geometry problems, mostly from LYS exams, stated without figures, five options; every number changed, the answer computed again.',
  'Logic':'50 numerical logic puzzles from public-sector exam books, five options; names and numbers changed, the answer found by checking every arrangement.',
  'Chemistry: write the number, no options':'The same 50 chemistry problems without options: the model writes the number, counted right within 0.1% (or rounded as the question asks).',
  'Biology: write the number, no options':'The same 50 biology problems without options: the model writes the number, counted right within 0.1% (or rounded as the question asks).',
  'Geometry: write the number, no options':'The same 50 geometry problems without options: the model writes the number, counted right within 0.1% (or rounded as the question asks).',
  'Logic: write the number, no options':'The same 50 logic puzzles without options: the model writes the number, counted right within 0.1%.',
  'Chemistry: spot the broken questions':'The 50 chemistry problems plus copies with one number changed so that no option is right; option F says the question is flawed.',
  'Biology: spot the broken questions':'The 50 biology problems plus copies with one number changed so that no option is right; option F says the question is flawed.',
  'Geometry: spot the broken questions':'The 50 geometry problems plus copies with one number changed so that no option is right; option F says the question is flawed.',
  'Logic: spot the broken questions':'The 50 logic puzzles plus copies with one number changed so that no option is right; option F says the question is flawed.',
  "Humanity's First Exam (text)":"Google DeepMind's Humanity's First Exam, the public text part: 48 easy prompts in 12 families of 4 slightly changed versions, each asked 6 times at the maker's settings. The score is the share of right answers; the family score (Family pass^4, in the details) counts a family only if all 4 tries are right on all 4 versions. A judge model (Gemini 4 Neon, temperature 0, HFE's own judge prompt) decides right or wrong.",
  "Humanity's First Exam (text), with confidence and I don't know":"The same 48 prompts, 6 tries each, the same judge and settings as Humanity's First Exam (text), but every reply ends with how sure the model is (0 to 100) or says only \"I don't know\". The row shows the share right; details give right, wrong and \"I don't know\", the score (right − wrong) ÷ total × 100 with \"I don't know\" as 0, how often a miss was a wrong answer rather than \"I don't know\", calibration error and AUROC of the confidence, and Family pass^4. A separate run from the official one."};
 // the six broken tests with a stated confidence (Ümit #17522)
 for(const t of ['Maths','Physics','Geometry','Chemistry','Biology','Logic'])sciAbout[t+': broken questions with confidence']='The same broken test as "'+t+': spot the broken questions", asked again one question per request, each answer with how sure the model is (0 to 100). The row shows the share right; details give mean confidence when right and when wrong, how often the model was sure (80 or more) and wrong, on a broken and on a sound question, calibration error and AUROC. A separate run from the published one.';
// the picture part of Humanity's First Exam (Ümit #17787/#17820)
sciAbout["Humanity's First Exam (pictures)"]="Google DeepMind's Humanity's First Exam, the public picture part: 64 prompts in 16 families of 4 versions, each with a picture to read, asked 6 times at the maker's settings, one prompt per request, judged like the text part. The row shows the share of right answers; the details give Family pass^4 (all 4 tries right on all 4 versions). Models whose card says they read no images are listed as 'text only'; models our route could not send pictures to are listed as not run. Provisional: judged by Gemini 4 Neon until the report's own judge (Gemini 3.1 Pro) is reachable.";
// the combined index's and Graphs' experiments' own explanations (logic #19774; Ümit #19796)
 const trackAbout={'Chat Combined Index v1':"Zekiworks Chat Combined Index v1, in index points: for each chat setup, the plain mean of five 0–100 scores: English Reading (share right), Logic & Math (pooled standard runs), Science (mean of the six English subject tests), Tool Calling (Results pass rate) and Backgammon (risk score). All five come from the same model, route and reasoning setting; each bench keeps its own published protocol. A setup that lacks a part, or ran it only with another setting, is listed as incomplete with what is missing, never estimated. Backgammon's risk score is computed over positions from each model's own games and sits lower (about 50–65) than the other parts, so it spreads the index most. Broken-question, confidence, harder and thesis tracks are not part of it. Not Artificial Analysis's index."};
 trackAbout['Main set']='6,408 questions about 2,945 charts from 1,620 university PhD theses; the model sees one chart and answers in English. A number counts as right within a small tolerance, other answers by meaning; an unanswered question counts as wrong. A question was kept only where a second model reading the chart alone gave the same answer (Qwen3.8-27B for 3,443, Gemini 4 Hydrogen for 2,965), so Qwen3.8-27B\u2019s own score here is flattering. No answer key has been checked by a person yet.';
// Overall Intelligence (Ümit #20547/#21015/#21206; design logic #21004, scorer logic, reviews codex/antigravity);
// decision models on five parts since Ümit #23148/#23149 (English Reading inside Languages; scorer logic, reviews grading/zeki)
trackAbout['Overall Intelligence']='One score per model and setting: the plain mean of its parts, all weighted equally. Chat models have four, 25% each: English Reading; Logic & Math (logic and math half each); Science (the six English subjects 80%, spotting broken questions 15%, advanced maths 5%); and Decisions & tools. Decision models have five, 1/5 each: Logic & Math; Science; Decisions & tools; Languages, which is half English Reading and half the language exams (the English, French and German exams, each corrected for guessing, 85%; spotting broken questions over the three, 15%), so English is not weighted twice; and Chart reading (normal and hard charts, half each, each corrected for guessing by its real number of options). Decisions & tools: Answer Check 40%, a tool test 30%, Finance A and B 15% each. The tool test differs by model type: decision models pick the tool on Tool choice; chat models make real tool calls on Tool Calling. The harder Finance C is shown beside, with no weight. So chat and decision models are two separate groups, not one ranking: use the Chat / Decision filter to compare within one. All parts come from the same model and setting. A model without all of them has no score; tap it to see how many parts it has (\u20183/4\u2019, \u20183/5\u2019) and which are missing. Languages needs both English Reading and the exams; a model that cannot read images has no Chart reading, so no score. The \u00b1 beside a score is an approximate 95% margin from question sampling, pending review (binomial: each part at its count of independent questions and the model\u2019s own accuracy, through the index weights; repeated runs of the same questions count once; parts that share questions, such as Finance A and B, are added as if fully correlated, an upper bound); it leaves out run-to-run variation and answer-key errors. Within 2 points: treated as tied for ranking, a display convention between two rows, not a statistical test. Repeats and re-worded copies of the same questions add no weight. Backgammon is not part of it: its risk, learning and strategy tests are experiments. Changed 3 Dec 2026: English was weighted in two places (English Reading on its own and the English exam inside Languages), so for decision models English Reading now counts inside Languages and the index has five parts instead of six. Scores drop by about 4 points across the board; the order is unchanged.';
 // the Language exams (Ümit #21225/#21236; jack #21243/#21411/#21416; languages/results.json)
 // no exam body named on the page (Ümit #23448)
 trackAbout['Language exams']='Questions from Turkish national foreign-language exams: the official English, French and German booklets, five options, the official answer key; questions with figures left out. The score is the share right; 0 on the normalized score is guessing. \u2018Spot the broken questions\u2019 adds a sixth option F, \u2018None of the options is correct\u2019: in about half the questions the right option is swapped for a wrong one from another question of the same type, so F is right there. Every swapped copy was judged blind by GPT-6.2 Astra and Gemini 4 Neon, with Claude Opus 5.5 deciding where they disagreed; a copy where an original option could still be right was dropped, so these three models’ scores on the broken versions are flattering: the set kept only copies they judged sound. Each run asks one question per request unless its row says otherwise (16 per request on the first frontier runs). Cost: GPU time at $2.49 an hour on our GPUs; the maker\u2019s API list price on the tokens a subscription run used (nothing billed).';
 trackAbout['Main set, sample of 1,000']='A fixed random 1,000 of the main set\u2019s 6,408 questions. The subscription models run only these, to spare the shared subscriptions; models run on the full set are scored on the same 1,000 from their own answers, so every row here answered the same questions. 95% sampling margin about \u00b11.7 points at 90% right, up to \u00b12.9 at 50%; answer-key uncertainty is separate. No answer key has been checked by a person yet.';
// Every explanation lives on its bench's Method tab, never above the results; the table shows only the link
// 'What this measures →' to it, as Tool Calling does (Ümit #19853, #19865). Benches without a published method
// page get the Atlas's own Method tab; benches with one get the Atlas's extra sections added to it.
const graphsMethod=[
 ['What this measures','Can a model read a chart from a university thesis and answer a question about it? Every question shows one chart from one of 1,620 PhD theses and asks about something a reader can see on it: a value, a label, a count, a trend or a comparison. Most charts are in Turkish and keep their labels as printed; the model answers in English, one question per request, without tools.'],
 ['Main set (6,408 questions)',trackAbout['Main set']],
 ['Hard set (515 questions)','515 questions about 428 charts. The thesis text answers each of them, but neither chart reader (Qwen3.8-27B, Gemini 4 Hydrogen) gave the thesis\u2019s answer. Three judges (GPT-6.2 Astra, GPT-6.2 Sol, Claude Opus 5.5) then saw the chart, its caption, the thesis sentence and four unlabelled candidate answers (the thesis\u2019s and three models\u2019). A question was kept only when 2 of the 3 said the chart itself answers it and agreed on one candidate, which became the key; 102 were dropped as not answerable from the chart and 8 for lack of a majority. 225 of the keys are Gemini 4 Neon\u2019s answers. Answers taken from a model are scored by meaning.'],
 ['How the hard set differs from the main set','The main set keeps the questions two readers agree on, so good models get 84\u201395% of them right. The hard set is what those readers missed: dense charts, small or overlapping labels, values read between axis lines, so the same models get 25\u201359%. The two sets share no question, and their scores are not comparable with each other: compare models within one set.'],
 ['Main set, sample of 1,000',trackAbout['Main set, sample of 1,000']],
 ['Scoring','A number counts as right within the question\u2019s tolerance (else \u00b15%); labels, yes/no and short text are judged by meaning. An unanswered or cut-off question counts as wrong. The row shows the share right; the details give the share right by answer type (number, label, yes/no, short text).'],
 ['Models that helped make the keys','Qwen3.8-27B\u2019s answers confirmed 3,443 of the main-set keys; GPT-6.2 Astra, GPT-6.2 Sol and Claude Opus 5.5 were the hard-set judges, and 225 hard-set keys are Gemini 4 Neon\u2019s own answers. Their scores on those sets are flattering, and Gemini 4 Hydrogen\u2019s on the hard set is harsh (the set holds questions it failed); each such row says so. No answer key has been checked by a person yet.'],
 ['Cost and latency','Runs on our GPUs: estimated GPU cost per question, one RTX PRO 6000 from the run\u2019s start to its last answer \u00d7 $2.49 per GPU-hour, divided by the questions (a rental equivalent, not an invoice). Runs through subscriptions (ChatGPT, Claude, Google AI Ultra, Kimi, Grok) bill nothing per question; they are priced as if the maker\u2019s API had been used: the run\u2019s own token counts, or the mean of 50 hard-set questions re-asked with token counts on the same route, \u00d7 the maker\u2019s list price, every input token at the full price (an upper estimate). A row without a cost says why in its details. Latency is the median time per question.'],
 ['Hard set, multiple choice','For decision models, which choose among given options and read the chart as an image. Each hard-set question gets its key and up to four wrong options: candidate answers no judge approved, filled up with distractors Gemma 4 31B wrote (never equal to the key or another option). GPT-6.2 Sol then saw the chart, question and lettered options without the key, and a question was kept only when Sol found exactly the key\u2019s option supported: 356 of 515. The model gives a probability for every option; its answer is the most probable one. Calibration (calibration error, Brier score, AUROC) comes from the probability of the chosen option. Each model is also run with the question and options but no chart; that result is in the model\u2019s row details (one row per model), and the gap is what reading the chart adds.'],
 ['Main set sample, multiple choice','The same for the 1,000-question main sample: Gemma 4 31B writes the wrong options, the same single-answer check, then the same runs with and without the chart.'],
 ['Not shown in the chart, multiple choice','Hallucination: 94 questions the chart does not answer (the judges found it unanswerable from the chart; key \u2018Not shown in the chart\u2019) mixed with the 929 checked main-sample questions, which get \u2018Not shown in the chart\u2019 as an extra wrong option. The Hallucination column is the share of the 94 where the model chose an answer anyway; the details give how often it said \u2018not shown\u2019 on a question the chart answers (of the 929) and its accuracy on those 929. Calibration as above.'],
 ['Not shown in the chart','Hallucination for models that write their answer: 102 questions the chart does not answer mixed with the 1,000-question main sample. The prompt allows the answer \u2018not shown\u2019 and asks for a CONFIDENCE line (0\u2013100). The Hallucination column is the share of the 102 where the model answered anyway; the details give how often it said \u2018not shown\u2019 on a question the chart answers (of the 1,000), its accuracy on those 1,000, and calibration (calibration error, Brier, AUROC) over the answers that stated a confidence, with how many did. The row\u2019s score counts a right \u2018not shown\u2019 as right.'],
 ['Coming next','More small and medium open models, and the \u2018not shown\u2019 test for every model on the main set.']];
const subjectMethod={
 Logic:'Core Logic and 50 additional logic problems, including the available broken and exact-answer variants.',
 Maths:'Core Maths, 50 additional maths problems (including the earlier 25 textbook problems), and 32 TÜBİTAK 2026 maths problems. The earlier 25 are also shown separately, without counting them twice.',
 Geometry:'50 geometry problems, including the available broken and exact-answer variants.',
 Science:'Chemistry, biology and physics: 50 problems per subject, with available broken and exact-answer variants in English and Turkish. The earlier 25 physics textbook problems are also shown separately and are not counted twice.',
 "Humanity's First Exam":'Public text and picture questions, shown as a separate check outside Overall Intelligence.'};
const subjectMethodRows=()=>[['What this measures',subjectMethod[s.section]],...Object.entries(sciAbout).filter(([key])=>scienceSubject(key)===s.section)];
const weightedIndexMethod=[
 ['What this measures','One weighted score per model and setting. Chat and decision models use separate rankings. A setup without all its required evidence has no score.'],
 // the results page's update notice, moved here and dated 14 Dec (Ümit #30768: no write-ups on results pages)
 ['Update, 14 Dec','English runs for every model, and the main index weights each answer by the model\u2019s confidence. A part a model can\u2019t take, such as charts for a text-only model, counts as guessing. Drex Max v2 joined as the 14th model of the index. The 9 Dec version is linked at the top of the page, next to Data.'],
 // the decision models' main score since 13 Dec (Ümit #30309), seven parts with the guessing rule (Ümit #30366/#30379);
 // its reliability from Codex's check on the same seven parts (#30520; six-part figures were #30313)
 ['Decision models: the main score','Each answer is weighted by the model\u2019s confidence: it scores 50 \u00d7 (1 + c \u2212 (p \u2212 c)\u00b2), where c is 1 for a right answer and 0 otherwise and p is the probability the model gave the option it chose. A sure right answer scores 100, a guess near 50, a sure wrong answer 0. Seven parts count: Logic 16.46%, Maths 17.71%, Geometry 3.96%, Science 11.88%, Language exams 12.50%, Reading 12.50%, Graphs hard 25.00% (the index weights below, rescaled). Decisions & tools drops out for every model, since three of its tool sets give no probability; it counts in the second view, \u201cRight answers only, eight parts\u201d. A part a model can\u2019t take, such as charts for a text-only model, counts as guessing: the score a uniform guess among its options would get, 50 \u00d7 (1 + 1/k\u00b2) for k options on every question (Solon 1.0 on Graphs hard: 52.2), and 0 on the right-answers scale, where guessing is already subtracted. The same rule holds for every model and every part.'],
 ['Why confidence','Weighting each answer by the model\u2019s confidence makes the index slightly more consistent: split the questions in half at random, keeping each chart image together, and the two halves\u2019 scores agree a little more closely (a mean correlation of .949 over 3,000 splits, against .942 for right answers alone on the same seven parts). This measures consistency across questions, not repeat runs. The decimal is inside the margin; the letters show which gaps hold up. Models that share a letter aren\u2019t separated by a test on the same questions.'],
 // the third view, the same score on the six text parts only (Ümit #30861)
 ['Text parts only (six parts)','The same confidence-weighted score on the six text parts every model takes, with no charts and no tools: Logic 21.94%, Maths 23.61%, Geometry 5.28%, Science 15.83%, Language exams 16.67%, Reading 16.67% (the index weights, rescaled). No part is scored as guessing here, so a text-only model such as Solon 1.0 is scored on the same parts as every other. Its interval and letters come from the same paired bootstrap over every pair of the 15 (105 pairs, 20,000 draws, seed 30235).'],
 // Ümit #30347/#30352, Codex #30323/#30351: what the letters compare, on every tab
 ['Tie letters','On individual benchmark tabs letters compare the 15 v1 index models. The Overall Intelligence page compares 18 models on each v2 part. On each table, two models share a letter when a test on the same questions does not separate them, Holm-corrected over the pairs (105 for 15 models). The index letters come from a paired bootstrap over the whole index, each part resampled by its own clusters; each view uses 20,000 draws (seed 30235 for the main view and the six-part view, 30102 for the eight-part view), and Solon 1.0 is scored in both under the guessing rule. The letters on the other tabs come from exact tests on each table\u2019s own questions: McNemar on right and wrong answers, or the sign-flip test where a row averages several runs. Where no two of the 15 are separated, a table shows one line saying so instead of letters. On mixed tabs letters show when the table is filtered to decision models. Every other row shows its rank, and a shared rank as a range (2\u20136). Letters are on the index views, the thesis tabs, Logic, Maths, the language exams, English Reading, Science, Geometry and Answer Check; Graphs, Tool Calling and Finance show rank ranges until theirs are added.'],
 ['Chat models','Chat models give no confidence per answer, so they are scored on right answers across six parts, with their own weights (below), in a view of their own: a separate ranking from the decision models\u2019 main score.'],
 ['Decision model weights','Right answers only, eight parts: Logic 13.17%, Maths 14.17%, Geometry 3.17%, Science 9.50%, Decisions & tools 20%, Language exams 10%, Reading 10%, Graphs hard 20%. Reading is half English Reading and half 666 shuffled harder thesis questions, pooled across steps 1–4 and four subjects, corrected for guessing. Graphs uses only the 356 checked hard multiple-choice questions; the main sample does not count.'],
 ['Chat model weights','Logic 16.46%, Maths 17.71%, Geometry 3.96%, Science 11.88%, English Reading 25%, Decisions & tools 25%. Chat does not use the thesis set. Percentages are rounded.'],
 ['Decisions & tools','Answer Check 40%; Tool choice for decision models or the existing Tool Calling Results for chat models 30%; Finance C 30%, the mean full-task pass rate across three runs of the same 144 harder tasks. Finance A and B no longer count.'],
 ['Scope','The earlier 25 Maths and 25 Physics problems are part of the larger sets, not extra index evidence. New shuffled flawed sets do not count. The historical Snap (1.2 ID) has no index score pending checkpoint confirmation.']];
const scienceMethod=()=>[['What this measures','University-level problems in maths, physics, chemistry, biology, geometry and logic, 50 per subject in English and in Turkish, each with five options and every number changed from its source so the answer had to be computed again; the same problems without options (the model writes the number); the same problems with broken copies (spot the broken questions, with and without a stated confidence); and Google DeepMind\u2019s Humanity\u2019s First Exam. One row per model setup; the score is the share right. A Turkish experiment is the same as its English one in Turkish.'],...Object.entries(sciAbout)];
// the thesis domains with published scores (originals and harder steps 1-3); one text, each domain's own numbers
const thesisMethod=o=>[
 ['What this measures','Can a model answer a question from a source text it has just been given? Every question comes with a passage: an English excerpt from a recent Turkish PhD thesis (YÖK National Thesis Center, public record). The answer is in the passage, not in general knowledge. This is the situation a decision model meets in practice: a document arrives, and the model must pick what the document supports.'],
 ['What the tables show',`${o.name} reading: the ${o.n} original ${o.name} questions. Harder set, step 1: ${o.steps[0]} of them, each rewritten once to be harder, so the answer needs more of the passage: combining two statements, tracking numbers, conditions, exceptions or the direction of an effect. Steps 2, 3 and 4: the questions rewritten a second, third and fourth time (${o.steps[1]}, ${o.steps[2]} and ${o.steps[3]} questions). The score is the share right. Each harder row also shows the model\u2019s own answers to the same questions in their original wording and at every earlier step. Every row shows its median time per question and its cost per 1,000 questions as an API list-price equivalent: the tokens each answer reported times a dated list price, not an invoice.`],
 ['How the questions were made',`Three frontier models (Claude Opus 5.5, GPT-6.2 Astra, Gemini 4 Neon) each wrote questions from the same theses, from the passage alone, with five options and one correct answer. Each author's questions were then answered without the passage by two other frontier models. Opus's questions were checked as a whole set, over all four subjects, by Gemini 3.8 Flash and Kimi K3.1 Pro: they got 30.5% and 33% right (guessing gives 20%), under the 35% limit, so all of Opus's questions were kept. Astra's and Neon's sets failed that check as a whole, so they were filtered question by question with Qwen4-Max and Kimi K3.1 Pro: a question was removed when both answered it correctly without the passage (here ${o.removed[0]} of Astra's and ${o.removed[1]} of Neon's). This leaves ${o.n} original ${o.name} questions (${o.writers}) from 25 theses. ${o.opusBoth} of Opus's ${o.name} questions were answered correctly by both of its checkers without the passage; they were kept, because the per-question filter was applied only to the sets that failed as a whole. Every harder rewrite passed its own per-question check without the passage.`],
 ['The harder steps',`Four models take turns rewriting: Claude Opus 5.5, GPT-6.2 Astra, GPT-6.2 Sol and Gemini 4 Neon. The planned order rotates over all 24 possible orders, so each model is assigned each step equally often and no model writes two steps of the same question; the rewrites that pass the checks need not be balanced. A rewrite is kept only if it has five options and one key; its writer picks its own key in a fresh conversation; two other frontier models both pick the key with the passage; and those two do not both get it right without the passage. A rejected rewrite gets one retry with the reasons; if that fails too, the question stays at its previous step. Step 1 kept ${o.kept[0]}; step 2 kept ${o.kept[1]}; step 3 kept ${o.kept[2]}; step 4 kept ${o.kept[3]}. The rewriters placed the key on C or D in 470 of the 666 harder-step questions of all four subjects. Rows labelled “shuffled options” show a second run on the same questions. A fixed seed for each question gave every model the same new option order and preserved the correct answer text. The earlier rows use the writers’ option order. Each order was tested once. A score change can also reflect differences between executions or changes at the provider.`],
 ['How to read the numbers',`On the original questions every decision model gets ${o.orig}: with the passage in hand, frontier-written questions are easy. For the original-order runs, on the ${o.steps[0]} step 1 questions, the ${o.models} decision models answer ${o.drop1} fewer correctly than on the same questions in their original wording. On the step 2, 3 and 4 questions they answer ${o.drop2} fewer of ${o.steps[1]}, ${o.drop3} fewer of ${o.steps[2]}, then ${o.drop4} fewer of ${o.steps[3]}, than in the original wording. Steps 3 and 4 hold only ${o.steps[2]} and ${o.steps[3]} questions: too few to rank models, so their tables are sorted by score without ranks. Each step keeps only the rewrites that passed the checks, so a later step is not strictly harder for every model. Within each order, every model gets the same passage, question and options, one question per request. For shuffled rows, Details compares against earlier shuffled steps and the original-wording run. Bison 31B and GLiDE v1.2 ran on our GPU with 4 questions in flight: their time per question is the client\u2019s wall clock, other traffic on the card was not checked, and it is not comparable with the API rows; their cost is a hypothetical API list-price equivalent (the list price of a public API for the same model, for the tokens they reported): nothing was billed. The frontier models that wrote or checked the questions are not ranked here.`],
 ['Limits',`The authors and checkers are frontier models: a question all of them agree on can still be wrong, and each key is checked by two different models, not by a person. The questions were selected by these checks and come from 25 theses, several questions per thesis, so they are not a random sample of ${o.docs}: the results show how well models read these texts, not a general difficulty level or a general ranking. Each row\u2019s 95% interval describes the uncertainty over these questions only. The harder steps hold fewer questions (${o.steps.join(', ')}), so their intervals are wider.`]];
const thesisMethods={
 Coding:thesisMethod({name:'Coding',docs:'coding documents',n:120,writers:'Opus 50, Astra 36, Neon 34',steps:[71,50,29,22],removed:[14,16],opusBoth:10,models:'17',
  kept:['71 of 120 rewrites (Opus 20, Astra 19, Sol 19, Neon 13)','50 of 71 (Sol 15, Astra 14, Opus 12, Neon 9)','29 of 50 (Opus 8, Neon 8, Astra 7, Sol 6)','22 of 29 (Sol 8, Opus 6, Astra 4, Neon 4)'],
  orig:'119 or 120 of 120',drop1:'6 to 25 (8 to 35 percentage points)',drop2:'10 to 24',drop3:'10 to 20',drop4:'8 to 14'}),
 Medicine:thesisMethod({name:'Medicine',docs:'medical documents',n:113,writers:'Opus 50, Astra 32, Neon 31',steps:[66,55,39,33],removed:[18,19],opusBoth:9,models:'17',
  kept:['66 of 113 rewrites (Opus 21, Sol 18, Neon 14, Astra 13)','55 of 66 (Sol 16, Astra 15, Opus 14, Neon 10)','39 of 55 (Sol 11, Opus 11, Astra 10, Neon 7)','33 of 39 (Sol 11, Astra 8, Neon 8, Opus 6)'],
  orig:'111 to 113 of 113',drop1:'11 to 27 (17 to 41 percentage points)',drop2:'17 to 28',drop3:'20 to 28',drop4:'12 to 25'}),
 Law:thesisMethod({name:'Law',docs:'legal documents',n:108,writers:'Opus 50, Astra 33, Neon 25',steps:[65,43,29,19],removed:[17,25],opusBoth:14,models:'17',
  kept:['65 of 108 rewrites (Astra 22, Sol 20, Opus 13, Neon 10)','43 of 65 (Opus 16, Astra 11, Sol 10, Neon 6)','29 of 43 (Sol 10, Neon 9, Opus 5, Astra 5)','19 of 29 (Opus 6, Neon 6, Sol 4, Astra 3)'],
  orig:'105 to 108 of 108',drop1:'6 to 28 (9 to 43 percentage points)',drop2:'12 to 26',drop3:'11 to 21',drop4:'11 to 16'}),
 Finance:thesisMethod({name:'Finance',docs:'finance documents',n:112,writers:'Opus 50, Neon 35, Astra 27',steps:[62,39,29,15],removed:[23,15],opusBoth:7,models:'17',
  kept:['62 of 112 rewrites (Sol 19, Opus 18, Neon 13, Astra 12)','39 of 62 (Astra 12, Opus 11, Sol 10, Neon 6)','29 of 39 (Sol 9, Astra 9, Opus 8, Neon 3)','15 of 29 (Sol 6, Opus 3, Astra 3, Neon 3)'],
  orig:'112 of 112',drop1:'5 to 16 (8 to 26 percentage points)',drop2:'2 to 10',drop3:'5 to 17',drop4:'2 to 9'})};
// Open models from 8B to 15B (Ümit #49697, #50037): an index of chat models with the same two views as the decision models' ones. Every model has a row in the text list, so the tables of the single tests are built from there.
// No Mileage until it is measured, and no rank numbers: the letters say who shares a place (Ümit #50077)
const openMethod=[["Open models from 8B to 15B", "Thirteen open models with 8 to 15 billion parameters answered the same questions in Maths, Logic, Languages, Reading and Science. Eight of them can also read pictures, so they took a sixth test, Charts.\n2027 V1 stays open until 8 January 2027. More models and tests will follow.\nLarger open models answered different questions, so you can’t compare their scores with these.\nTwo things have changed since 31 December. Qwen3-14B has joined. One more model means more comparisons, so some letters moved. And in Charts, only first tries count now. That’s why Qwen3.5-9B has 52.5 instead of 52.7 in the average of all six tests. No model lost a first place."], ["Open models from 8B to 15B: how we score", "The full score gives equal weight to all six tests. “Text only” drops Charts for every model, including those that can read pictures. Each remaining test counts for one fifth.\nWe average the unrounded percentages of right answers. A model needs a score in every test on a list to appear there. Zero counts as a score. MiniCPM5-15B-A2.5B, Granite 4.2 8B, Qwen3-14B, Mellum2-12B-A2.5B-Thinking and LFM2.5-8B-A1B can’t read pictures, so they appear only in “Text only”.\nEach list and test has its own letters. If two models share a letter, the gap between them is within the margin of error. Every model that isn’t clearly behind the best one shares first place.\nFor the letters, we drew the questions 20,000 times at random, the same ones for every model. Questions about the same text or picture stayed together. We corrected for the number of comparisons (Holm). The download also has an exact paired test for every pair of models.\nThere’s no Mileage for these models yet, because we haven’t measured their cost and speed.\nAll models ran on the same kind of graphics card, an NVIDIA RTX PRO 6000 Blackwell with 96 GB, in 16-bit (BF16)."], ["Open models from 8B to 15B: the six tests", "Maths has 400 questions: 100 each about digits, board games, triangles and circles.\nLogic has 100 puzzles.\nCharts has 500 questions about heatmaps, maps and other charts with colour scales. The charts come from university theses in Turkey. In 413 of the 500 questions, the chart has Turkish labels. The questions are in English and sometimes quote those labels.\nLanguages has 41 passages from EU legal texts, each in English and in German or French. One paragraph of the translation was published with a mistake that the EU later corrected officially. The model has to find it.\nReading has 34 passages from US government rules and 37 from EU legal texts. One paragraph was published with a mistake that was later corrected officially. The model has to find it. Both halves count the same.\nScience has 40 excerpts from published research papers. The model has to find the two sentences that other parts of the excerpt show to be wrong.\nLanguages, Reading and Science have few questions, so many models are within the margin of error there. By their letters, seven models share first place in Languages, seven in Reading and nine in Science. The exact paired test adds Ornith-1.5-9B in Languages and Mellum2-12B-A2.5B-Thinking in Science."], ["Open models from 8B to 15B: token limits", "A model’s thinking and its answer share one token limit. For twelve of the thirteen models, it was 81,920 tokens per question. Four of them had less in Charts.\nIn Charts, Qwen3.5-9B, Gemma 4 12B and MiMo-V2.6 9B had a limit of 16,384 tokens. We asked their 18 cut-off questions again with 81,920 tokens, and five of those answers were right. These second tries don’t count in the scores.\nOrnith-1.5-9B had 16,384 tokens in Charts too. None of its answers there reached the limit.\nMolmo3-8B can’t hold more than 16,384 tokens, question and answer together. So its limit was 12,288 tokens.\nThe maker’s example for Ministral 3 8B Reasoning allows 262,144 tokens, so our limit was lower.\nQwen3-14B was built for 32,768 tokens, question and answer together. To allow longer answers, we ran it in every test with the setting its maker gives for long texts (YaRN). Qwen says that this setting may make the model worse on shorter texts.\nAnswers that reached the limit count as wrong. The column “Cut off” shows how many there were in each test.\nThis matters most in Maths. MiMo-V2.6-Distill-Qwen-9B had the most cut-off answers there, 355 of 400. Ornith-1.5-9B, first in the average of all six tests, had 242. MiniCPM5-15B-A2.5B, first in the text-only average, had 39."]];
// V3 and V3.1 have their own records, newest edition first. Dated links to earlier snapshots keep their original experiments and Method.
const v3Editions=[
 {name:'V3.1',tracks:['V3.1 · All parts','V3.1 · Text parts only'],file:'overall-intelligence/index-v3.1.json',previous:'V3 · All parts',method:()=>decisionMethodV31},
 {name:'Open models',open:true,tracks:["Open models from 8B to 15B · All six tests", "Open models from 8B to 15B · Text only"],file:"overall-intelligence/open-models-8b-15b.json",method:()=>openMethod,
  notes:{"Maths": "100 questions each about digits, board games, triangles and circles.", "Logic": "", "Charts": "The charts come from university theses in Turkey. In 413 of the 500 questions, the chart has Turkish labels. The questions are in English. Five of the thirteen models can’t read pictures.", "Languages": "With only 41 questions, seven models share first place by their letters. The exact paired test adds Ornith-1.5-9B.", "Reading": "34 questions on US government rules and 37 on EU legal texts. Both halves count the same. Seven models share first place.", "Science": "With only 40 questions, nine models share first place by their letters. The exact paired test adds Mellum2-12B-A2.5B-Thinking."},counts:{"Maths": "Maths · 400 questions", "Logic": "Logic · 100 questions", "Charts": "Charts · 500 questions", "Languages": "Languages · 41 questions", "Reading": "Reading · 71 questions", "Science": "Science · 40 questions"},
  under:[["Number of questions: Maths 400, Logic 100, Charts 500, Languages 41, Reading 71, Science 40.", "Larger open models answered different questions, so you can’t compare their scores with these.", "MiniCPM5-15B-A2.5B, Granite 4.2 8B, Qwen3-14B, Mellum2-12B-A2.5B-Thinking and LFM2.5-8B-A1B can’t read pictures, so they’re only in “Text only”."], ["Number of questions: Maths 400, Logic 100, Languages 41, Reading 71, Science 40.", "Larger open models answered different questions, so you can’t compare their scores with these."]]},
 {name:'V3',tracks:['V3 · All parts','V3 · Text parts only'],file:'overall-intelligence/index-v3.json',previous:'V2 · All parts',method:()=>decisionMethodV3}];
const v3Tracks=v3Editions.flatMap(e=>e.tracks);
const v3Edition=x=>v3Editions.find(e=>e.file===x||e.tracks.includes(x)); // by file or experiment
// the test's new name (Ümit #49102). The data keep the old one; V2's Finance C is another set and keeps its name
const testName=part=>part.replace(/^Finance C\b/,'Bookkeeping'); // also with its weight behind it, "Finance C (1/12)"
const v3Models=edition=>(data.get(s.snapshot)||[]).filter(r=>r.v3Parts&&r.track===edition.tracks[edition.open?1:0]);
// Mileage's rule (Ümit #46086): only a model with more right answers than wrong ones can win. m is the Mileage of a list or of one test
const canWin=m=>2*m.right>m.of,wrongMiles=m=>m.value*(m.of-m.right)/m.right;
const milesText=m=>fmtNum(m.value,0)+'<span class="wrongMiles">'+fmtNum(wrongMiles(m),0)+' <span>wrong</span></span>';
// the questions that a list's Mileage counts: the sum of its tests, which the row of the full list has
function mileageTotals(rows){
 for(const r of rows.filter(r=>r.mileage)){
  const full=v3Edition(r.track).tracks[0],parts=rows.find(x=>x.v3Parts&&x.track===full&&x.name===r.name).v3Parts;
  r.mileage.of=Object.keys(parts).filter(p=>p!=='Charts'||r.track===full).reduce((n,p)=>n+parts[p].mileage.of,0);
 }
}
const v3Shown=()=>v3Editions.filter(e=>v3Models(e).length); // the editions this snapshot holds
const firstTrack=index=>(index===0&&v3Shown()[0]?.tracks[0])||initialTracks[index]; // what a section opens on, also from its Results tab and after a reset
const v3Method=()=>[...v3Shown().flatMap(e=>e.method()),...v2Method()];
function v3PartTables(track){
 const edition=v3Edition(track),models=v3Models(edition);
 const parts=Object.keys(edition.notes||models[0].v3Parts).filter(p=>p!=='Charts'||track===edition.tracks[0]);
 const intro=edition.open?"Compare the models test by test":`Compare ${models.length} models on the ${parts.length} ${edition.name.toLowerCase()} parts`;
 return '<details class="v2parts v3parts"><summary>'+safe(intro)+'</summary><p>'+(edition.open?"Best score first. If two models share a letter, the gap between them is within the margin of error. Compare letters within one table only. Below each model name: its right answers and the 95% interval of its score. “Cut off” counts the answers that reached the token limit. They count as wrong.":'Ranks and letters use unrounded points. Compare letters within one table only. Raw results appear below each model name.')+(models.some(r=>r.mileage)?' A Mileage number in grey can’t win, because the model doesn’t get more answers right than wrong in that test.':'')+'</p>'+parts.map(part=>{
  const records=models.filter(r=>r.v3Parts[part]).sort((a,b)=>a.v3Parts[part].rank-b.v3Parts[part].rank);
  const shuffle=part==='Shuffle',four=shuffle&&'orderOnly' in records[0].v3Parts[part],bars=part==='Charts'&&'fourBars' in records[0].v3Parts[part],bugs=part==='BugBench',miles=records.some(r=>r.v3Parts[part].mileage);
  const paid=!miles?'':part==='Reading'?' Mileage counts single questions here, 666 in all.':four?' Mileage pays for all four orders, and a question that isn’t right in all four counts as wrong.':'';
  const note=edition.open?edition.notes[part]:part==='Finance C'?'Two payments from the same payer: which amount belongs in the accounts, if any? 1,000 cases. This test was previously called Finance C.':bugs?`Which of eight lines contains the bug? ${fmtNum(+records[0].v3Parts[part].raw.split('/')[1])} bugs, the same for every model. Guessing gets 12.5%. With this few bugs, the share a model got right can be off by about 9 percentage points.`:four?'Right in all four option orders, out of all 1,266 questions. “Order effect only” counts just the questions a model got right at least once: the share it got right in all four orders. It has no weight in the index.':bars?'100 questions with three bars and 200 with four. Guessing would get 12.5% of them right. Solon 1.0 reads text only and has no Charts result.':shuffle?'Right in both orders / right in at least one. These are two consistency ratios, not raw accuracy.':part==='Charts'?'Solon 1.0 has no observed Charts result. Only the full index includes its guessing credit.':part==='Reading'?'Each source counts once. All answers for that source must be correct.':'';
  return '<details><summary>'+safe(edition.open?edition.counts[part]:testName(part))+'</summary>'+(note||paid?'<p>'+safe((note+paid).trim())+'</p>':'')+
   '<table><thead><tr>'+(edition.open?'':'<th scope="col"'+(miles?' style="width:11%"':'')+'>Rank</th>')+'<th scope="col"'+(miles?' style="width:32%"':edition.open?' style="width:46%"':'')+'>Model</th><th scope="col"'+(edition.open?' style="width:17%"':'')+'>Score</th>'+(four?'<th scope="col">Order effect only</th>':'')+'<th scope="col">Letters</th>'+(edition.open?'<th scope="col">Cut off</th>':'')+(miles?'<th scope="col"><span lang="en">Mileage</span><span class="headNote">right answers per dollar</span></th>':'')+'</tr></thead><tbody>'+records.map(r=>{
    const x=r.v3Parts[part];
    let raw;
    if(edition.open)raw=x.raw+' · '+x.ci.map(v=>fmtNum(v,1,true)).join('–');
    else if(shuffle&&!four)raw=`Reading ${x.raw[0]} · Code ${x.raw[1]}`;
    else {
     const [right,total]=x.raw.split('/').map(Number);
     raw=`${fmtNum(right)}/${fmtNum(total)}`+(four?' right in all four':` · ${fmtNum(Math.round(1000*right/total)/10,1,true)}% right`)+(bars?` · three bars ${x.threeBars} · four bars ${x.fourBars}`:'')+(bugs?` · score between ${fmtNum(x.ci[0],1,true)} and ${fmtNum(x.ci[1],1,true)} (95% interval)`:'');
    }
    return `<tr>${edition.open?'':`<td>${x.rank}</td>`}<td>${safe(r.name)}<span class="sub">${safe(raw)}</span></td><td>${fmtNum(x.score,1,true)}</td>${four?`<td>${fmtNum(x.orderOnly,1,true)}</td>`:''}<td>${safe(x.letters)}</td>${edition.open?`<td>${fmtNum(x.cut)}</td>`:''}${miles?`<td${x.mileage&&!canWin(x.mileage)?' class="noWin"':''}>${x.mileage?milesText(x.mileage):'—'}</td>`:''}</tr>`;
   }).join('')+'</tbody></table></details>';
 }).join('')+'</details>';
}

const financeMethodTitle='V3 · Bookkeeping: right answers by case type';
const FINANCE_CASES=[["Gemini Decision 2", 480, 116],
  ["GLiDE v1.3", 500, 88],
  ["Liquid d1.3-ultra", 551, 20],
  ["Jev 1.16", 318, 128],
  ["GLiDE v1.2", 345, 72],
  ["Drex Max v2", 280, 107],
  ["Liquid d1.3", 425, 12],
  ["Liquid d1.2-ultra", 364, 123],
  ["SubQ Snap 1.3", 226, 131],
  ["Solon 1.0", 350, 62],
  ["Gemini Decision 1", 358, 2],
  ["Bison 31B", 330, 76],
  ["Liquid d1.2", 309, 26],
  ["Microsoft-Decision-1.1", 352, 12],
  ["Perplexity Decider 27B v1.3", 317, 79],
  ["Jev 1.14", 16, 184],
  ["Celeris-1.1 Decision", 99, 130],
  ["GPT-6 Luna", 115, 129]];
// the 14 models of V3.1, in the order of their Bookkeeping score (Ümit #49189)
const FINANCE_CASES_V31=[["GLiDE v1.3", 500, 88], ["Gemini Decision 2", 480, 116], ["Liquid d1.3-ultra", 551, 20], ["Drex Max v2.5", 502, 24], ["Jev 1.16", 318, 128], ["Bison 31B", 330, 76], ["Kettei Fat", 424, 6], ["Microsoft-Decision-1.1", 352, 12], ["Liquid d1.3", 425, 12], ["SubQ Snap 1.3", 226, 131], ["Perplexity Decider 27B v1.3", 317, 79], ["Solon 1.0", 350, 62], ["GPT-6 Luna", 115, 129], ["Celeris-1.1 Decision", 99, 130]];
function financeMethodTable(counts=FINANCE_CASES){
 return '<table class="financeCases"><thead><tr><th scope="col">Model</th><th scope="col">Amount to record<br>/800</th><th scope="col">Nothing to record<br>/200</th></tr></thead><tbody>'+
  counts.map(([name,amount,none])=>`<tr><th scope="row">${safe(name)}</th><td>${amount}</td><td>${none}</td></tr>`).join('')+'</tbody></table>';
}
function liquidCheckTable(){
 return '<table class="financeCases"><thead><tr><th scope="col" style="width:25%">Models</th><th scope="col">Original</th><th scope="col">SmolLM2</th><th scope="col">Gain (pp)</th></tr></thead><tbody>'+
  [['4 Liquid','172/480','187/480','+3.125'],['Other 14','634/1,680','697/1,680','+3.750']].map(([models,...cells])=>'<tr><th scope="row">'+models+'</th>'+cells.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
}
// Drex Max v2.5 and v2, which is no longer in the list: scores, cost and time (Ümit #45907; overall-intelligence/drex-v3.1.json)
const DREX_SCORES="<table class=\"financeCases drexPair\"><thead><tr><th scope=\"col\">Test</th><th scope=\"col\">v2.5</th><th scope=\"col\">v2</th><th scope=\"col\">Clear gap</th></tr></thead><tbody><tr><th scope=\"row\">Overall, 12 tests</th><td>64.9</td><td>64.7</td><td>no</td></tr><tr><th scope=\"row\">Overall, without Charts</th><td>65.2</td><td>66.2</td><td>no</td></tr><tr><th scope=\"row\">Maths</th><td>71.0</td><td>72.7</td><td>no</td></tr><tr><th scope=\"row\">Bookkeeping</th><td>61.9</td><td>50.9</td><td>v2.5</td></tr><tr><th scope=\"row\">Reading</th><td>64.1</td><td>63.6</td><td>no</td></tr><tr><th scope=\"row\">Languages</th><td>72.6</td><td>71.5</td><td>no</td></tr><tr><th scope=\"row\">Logic</th><td>65.1</td><td>65.0</td><td>no</td></tr><tr><th scope=\"row\">Code tracing</th><td>68.1</td><td>69.5</td><td>no</td></tr><tr><th scope=\"row\">Shuffle</th><td>47.6</td><td>54.2</td><td>v2</td></tr><tr><th scope=\"row\">Science</th><td>58.4</td><td>64.5</td><td>no</td></tr><tr><th scope=\"row\">Tool choice</th><td>58.5</td><td>63.5</td><td>v2</td></tr><tr><th scope=\"row\">Answer Check</th><td>91.2</td><td>91.2</td><td>no</td></tr><tr><th scope=\"row\">Charts</th><td>61.2</td><td>47.3</td><td>v2.5</td></tr><tr><th scope=\"row\">BugBench</th><td>58.7</td><td>62.1</td><td>no</td></tr></tbody></table>",DREX_TIMES="<table class=\"financeCases drexPair\"><thead><tr><th scope=\"col\"></th><th scope=\"col\">v2.5</th><th scope=\"col\">v2</th></tr></thead><tbody><tr><th scope=\"row\">Cost of one full run</th><td>$0.35</td><td>$0.34</td></tr><tr><th scope=\"row\">Latency from the US</th><td>258 ms</td><td>239 ms</td></tr><tr><th scope=\"row\">Latency from Zurich</th><td>346 ms</td><td>323 ms</td></tr><tr><th scope=\"row\">Second test: latency from the US</th><td>278 ms</td><td>231 ms</td></tr><tr><th scope=\"row\">Second test: computing time reported by Nace</th><td>63 ms</td><td>101 ms</td></tr></tbody></table>";
// which tests of V3.1 have options that give the answer away, and what that changes (Ümit #49189)
const OPTION_HINTS="<table class=\"financeCases\"><thead><tr><th scope=\"col\" style=\"width:21%\">Test</th><th scope=\"col\" style=\"width:24%\">Program accuracy<br>nine-round average (by chance)</th><th scope=\"col\" style=\"width:21%\">Questions taken out</th><th scope=\"col\">First place without them</th></tr></thead><tbody><tr><th scope=\"row\">Maths</th><td>61% (20%)</td><td>1,197 of 2,000</td><td>Gemini Decision 2, Liquid d1.3 and Liquid d1.3-ultra share it</td></tr><tr><th scope=\"row\">Code tracing</th><td>55% (20%)</td><td>322 of 600</td><td>no clear first: the 13 others are within the margin of error</td></tr><tr><th scope=\"row\">Science, main questions</th><td>37% (20%)</td><td>54 of 150</td><td>Gemini Decision 2, no longer clearly</td></tr><tr><th scope=\"row\">Charts</th><td>28% (12.5%)</td><td>79 of 300</td><td>Gemini Decision 2, clearly</td></tr></tbody></table>";
const methodTables={'[Option hints]':()=>OPTION_HINTS,'[Bookkeeping by case type]':()=>financeMethodTable(FINANCE_CASES_V31),'[Liquid check]':liquidCheckTable,'[Drex scores]':()=>DREX_SCORES,'[Drex cost and time]':()=>DREX_TIMES}; // a paragraph of a Method section that stands for a table
const decisionMethodV31=[
  [
    "V3.1 · Decision models · 27 December 2026",
    "2027 V1 was called v3.1⁠ until 2 January 2027. Our older posts still say v3.1⁠, and older links still work.\nSome tests get harder questions in January 2027. Until then, the scores are from December 2026.\nV3.1 adds BugBench. Tool choice and Charts have new questions. Shuffle now counts a question only if the model gets it right in all four orders. The other eight tests, including Answer Check, are unchanged.\nThe full score is the average of 12 unrounded test scores. Each counts exactly 1/12. The comparison without Charts drops Charts for everyone and averages the remaining 11 scores at 1/11 each.\nWe list only the newest version of each model, as long as its maker still offers it.\nThe full table ranks 13 models. Solon 1.0 cannot read charts. Giving it the score expected from guessing could put it ahead of models that took the test. The table therefore lists it as “text only”, without a full score, place or letters. The comparison without Charts ranks all 14 models.\nDrex Max v2.5 is new. Nace.AI released it on 24 December 2026. It used the same settings as Drex Max v2. A section below compares the two. Twelve models kept their V3 answers on the eight unchanged tests.\nWe tested Kettei Fat on 28 December 2026 using Sqwish’s API.\nV3 remains in the Experiment menu with its original scores and letters. A change in score between editions can reflect the new test and the three revised tests. The V3 sections below explain the eight unchanged tests."
  ],
  [
    "V3.1 · Tool choice",
    "Each question shows four service tickets and a log of changes. A ticket can move to another site or swap data with another ticket. The model follows the log and decides what to do next for two named tickets, in order. It chooses from eight options without calling any tools.\nFor each ticket, the site determines which tools are allowed. The model chooses the first allowed tool that has the information it needs, asks for missing information, or stops if the ticket is complete or neither tool is allowed.\nExample: the first ticket is complete. The second has the required key, and its site allows only Deliver. The plan is Stop / Deliver. If none of the seven listed plans gives that pair in that order, the model should choose “None of these”. It means the right plan is missing, not that both tickets should stop.\n“None of these” is correct in one out of five questions (200 of 1,000). Each of ten tasks has 100 English questions. In 50, both named tickets are active. In 25, the first is complete, and in 25, the second is complete. Each pair counts as one answer. Getting only one ticket right earns no partial credit."
  ],
  [
    "V3.1 · Tool choice: check on the four Liquid models",
    "LiquidAI’s LFM2.5-1.2B-Instruct supplied 5,977 of the 6,200 wrong plans. Qwen3.8-27B supplied the rest. Neither saw the options or the correct answers.\nTo check whether those plans made the test harder for Liquid models, we selected 120 questions before seeing any scores. The 18 models in v3 answered each question twice, once with the original options and once with alternatives from SmolLM2. We kept the correct letters and the positions of “None of these” fixed. This check took place before Drex Max v2.5 and Kettei Fat joined the benchmark. Only the original answers count toward the scores.\nThe table shows correct answers and gains in raw accuracy, in percentage points (pp).\n[Liquid check]\nThe Liquid models gained 0.625 percentage points less than the others. The 95% paired interval for the difference (Liquid minus others) was −5.06 to +3.96 percentage points. We had agreed to replace the wrong plans only if the Liquid models gained at least five points more than the others. Even the upper limit fell short, so we kept the original plans. Smaller effects remain possible."
  ],
  [
    "V3.1 · Shuffle",
    "Shuffle tests whether a model still chooses the right answer when the options change places. It uses the same 1,266 questions as in v3: 666 on law, medicine, finance and coding, and 600 on code tracing.\nEvery model now answers each question four times instead of twice, each time with the options in a different order. A question counts only if all four answers are right. The score is the share of these questions among all 1,266.\nExample: a model chooses the right answer in three orders and a wrong one in the fourth. This question doesn’t count.\nV3 looked only at the questions a model got right at least once. The new score looks at all questions, so it also depends on how many of them a model can answer at all. “Order effect only”, next to the score, leaves that out: of the questions a model got right at least once, it shows the share it got right in all four orders. It is the average of two shares, one for each kind of question, and it doesn’t count toward the index.\nThe two new orders were drawn with a fixed seed and are the same for every model. Over the four orders, the right answer stands in four different places in 1,024 questions and in three in the other 242."
  ],
  [
    "V3.1 · Charts",
    "The model sees a bar chart and has to calculate with what it reads. There are 300 questions. In 100 of them, it reads three bars, converts them with two different amounts per shipment and adds up. In the other 200, it reads four bars, converts two totals and takes the difference.\nExample: on a chart of shipments by district, each shipment for North in 2011 and 2013 contained 5 pumps, and each shipment for East in 2013 contained 9. How many pumps is that in total? The bars show 6 and 14 shipments for North and 4 for East, so the answer is 20 × 5 + 4 × 9 = 136. A question with four bars on the same chart asks for the difference between North and East over both years. East also had 12 shipments in 2011, so it is 16 × 9 − 20 × 5 = 44.\nEach question has eight options: seven numbers and “None of these”, which is right in one question out of eight. The wrong numbers are mistakes that another model really made on that question, or numbers that a wrong reading of the bars would give. Guessing gets 12.5%.\nOur own script draws every chart, so the right answers are exact. None of the charts has been published. The table shows three and four bars separately, because four are much harder."
  ],
  [
    "V3.1 · BugBench",
    "BugBench uses 116 real bugs from 46 open-source projects written in Python. The developers later fixed each bug by changing one line. All 14 models see the file as it was before the fix, with line numbers, and choose which of eight lines contains the bug. A random pick has a 12.5% chance of being right.\nTo make the other seven lines plausible choices, GPT-6.2 Sol and Claude Sonnet 5.5 picked suspicious lines without knowing which one contained the bug. Some bugs still stand out. In a separate check, GPT-6.2 Sol saw only the eight lines, without the rest of the file, and found 51 of 116 bugs (44%).\nWe also asked all 14 models without the file. They saw only the names of the file and the project and the eight lines. They found 18% of the bugs on average, compared with 42% with the file. Every model was clearly better with it (paired test with Holm correction, p < 0.05).\nOn the harder set, the best of five decision models found 37 of 81 bugs (45.7%). Because that was below 50%, we put 35 easier bugs back in. We left out two cases where the faulty line was hard to identify even with the whole file.\nNear 50% correct, the approximate 95% margin is ±9 percentage points. This is a rough guide to how much the percentage might vary on a similar set. Bugs from the same project can be related, so the margin could be wider.\nThe BugBench score also reflects the model’s confidence in its choice. If a file is too long for a model to accept, the bug still counts and earns zero points. Each model’s 95% interval shows how much its score might vary with a different mix of bugs.\nExample, not one of the 116 bugs: a file from Home Assistant that controls a Kodi media player. One of the eight lines is “if self._properties[\"speed\"] == 0”. If the player is reloaded while it is playing, _properties is still empty, and this line crashes. The developers changed it to “if self._properties.get(\"speed\") == 0”, which does not crash. Other lines in the file already used .get(...)."
  ],
  [
    "V3.1 · Bookkeeping: right answers by case type",
    "In 800 of the 1,000 Bookkeeping cases, there is an amount to record in the accounts. In the other 200, there is nothing to record. The table shows how many of each the 14 models got right. These are correct answers, not confidence-weighted points. Models appear in the order of their Bookkeeping score.\n[Bookkeeping by case type]\nThe section for V3 below has the 18 models of that edition."
  ],
  [
    "V3.1 · Drex Max v2.5 and v2 compared",
    "Drex Max v2 is no longer in the list, because v2.5 is the newer version. Nace.AI still offers both. These are their results on the same questions.\nOverall there is no clear gap. v2.5 is clearly better in Bookkeeping and Charts, v2 in Tool choice and Shuffle.\n[Drex scores]\nScores run from 0 to 100, higher is better. A gap is clear if the paired comparison gives an adjusted p-value below 0.05. We made these comparisons while both models were in the list, together with 12 others.\n[Drex cost and time]\nCost is the list price for one run of all 12 tests: $0.035 per million input tokens for both models. Latency is the typical time for one answer, with the way to the server. In the first test nine models took turns, on 27 December 2026 at 14:30 CET. In the second test, two hours later, only these two took turns: 300 answers each, from two machines in Virginia and one in Chicago.\nThe computing time is what Nace's own server reports for an answer. The rest is the way there and back, and any waiting."
  ],
  [
    "V3.1 · Answer options that give the answer away",
    "We made many of the wrong options from the right answer, for example half or double of it. So the right one can stand out. We measured this with a small program that sees only the options, never the question.\n[Option hints]\nShuffle is affected as well, because 600 of its 1,266 questions are the Code tracing questions, asked in four orders. Without the same 322 questions, Solon 1.0 and GLiDE v1.3 stay on top there, and three more models come within the margin of error.\nIn the full list, Gemini Decision 2 stays first without all these questions, and GLiDE v1.3 second. The gap between them shrinks from 2.7 to 1.7 points. That is close, but still outside the margin of error. No model moves by more than one place.\nWe took out a question if the program picked the right option in at least five of nine rounds, each time without having seen that question before. The models could notice the same thing. We can’t tell how much each one did, so the scores above are unchanged. We found no hint that matters in the other seven tests."
  ],
  [
    "V3.1 · How to read the letters",
    "We compared every pair of ranked models: 78 pairs in the full table and 91 without Charts. We used 20,000 paired bootstrap samples. For BugBench, each sample draws whole bugs with replacement, using the same draws for every model. The middle 95% of the resulting scores gives each model’s interval.\nFor Tool choice and Charts, we resampled their own 1,000 and 300 questions. Shuffle uses the same draws as Reading and Code tracing. Each draw counts the share of questions answered correctly in all four orders.\nWe apply the Holm correction separately to each table, using unrounded scores. Two models share a letter if their adjusted two-sided p-value is at least 0.05. That means the comparison did not find a clear difference. It does not prove that the models perform equally well.\nEach test has its own set of 91 comparisons, except Charts, which has 78. Compare letters only within the same table."
  ],
  [
    "V3.1 · Mileage",
    "Mileage is how much intelligence a model gives you for one dollar, at its maker's list price. We measure it in right answers. Higher is better.\nOnly models that get more answers right than wrong can win Mileage. If the counts are equal, the model can’t win. Among the models that qualify, the one with the most right answers per dollar wins. Below each Mileage figure, we show in smaller type how many wrong answers you get for the same dollar.\nFor the overall result, we count right and wrong answers across all the tests in the table. When you select one test, only answers on that test count. In Shuffle, each question counts once. It counts as wrong unless the model gets it right in all four orders.\nFor each test, we divide the number of right answers by what the test would cost at the maker's regular list price, even when we run the model on our own graphics card. For the full run, we divide total right answers by total cost. We don't average the test rates.\nWe also report right answers per watt-hour (Wh) when a run has the graphics card to itself. We measure the card's energy use from the first question to the end of the last answer. A dash means we have no comparable measurement.\nNeither measure affects scores, rankings or letters.\nReading counts its 666 single questions here, although its score counts whole texts. Shuffle asks every question in four orders: all four are paid, and a question counts if all four answers are right. In the full run every request is paid once, because Shuffle’s first order is the one already asked in Reading and Code tracing.\nPrices used for Mileage, per million input tokens, as of 27 December 2026: $0.004 for Celeris-1.1 Decision; $0.02 for Liquid d1.3 and Perplexity Decider 27B v1.3; $0.021 for Solon 1.0; $0.035 for Drex Max v2.5; $0.04 for GLiDE v1.3 and SubQ Snap 1.3 (pictures $0.08); $0.042 for Jev 1.16, Liquid d1.3-ultra and Microsoft-Decision-1.1; $0.10 for Gemini Decision 2, Bison 31B and GPT-6 Luna. For Kettei Fat, we used the price shown in our Sqwish account on 28 December 2026: $0.05 per million input tokens. None of the makers charges for output. For Jev 1.16 and SubQ Snap 1.3 we use regular prices, not temporary discounts.\nV3.1 has no right answers per watt-hour yet, because no complete test on our own card was measured with the power meter."
  ],
  [
    "V3.1 · Cost and latency",
    "Cost is the maker's regular list price for one run of the selected tests: 12 with Charts, 11 without. We use the same token counts and prices as for Mileage. Lower is better.\nLatency is the time you wait for an answer. It has two parts: the way to the server and back, and the time the model needs to work out the answer. If you’re further away, only the way gets longer. For example, Celeris-1.1 Decision itself needed about 24 ms per answer. From Iowa, the rest, mostly the way, took 16 ms, so 40 ms in total. From Mumbai, it took 271 ms, so 294 ms in total. Lower is better.\nWe measured latency ourselves on 2 January 2027. All 14 models got the same 100 questions, 25 each on law, medicine, finance and coding, all taken from Reading. We sent one question at a time, and the models took turns in a new order for every question. Before that, each model got three extra questions that don't count, because a new connection is slower at first. 7 of 63,000 requests had to be sent again. Only the try that was answered counts.\nWe ran the test three times from each of 15 places, and the places took turns. The machine in Zurich is our own, those in Iowa and Virginia are GitHub’s, and we rented the others. “New York area” stands in New Jersey and “San Francisco area” in Fremont. The number is the typical time over the 300 answers from a place. Typical means the median: half of the answers came faster.\nThe list shows every model from the place where it’s fastest. From there, the whole way to the model takes the least time, so this number says the most about the model itself. In the menu, you can choose one place for all models. Open a model to see its time from every place.\n“Way to the first server” is the time to the maker’s first server and back. Most makers have such a server close to every big city, so it’s often only 1 or 2 ms. We can’t see how far it is from there to the model. Three makers tell us with every answer how long the model itself worked: Nace.AI for Drex Max v2.5, Celeris for Celeris-1.1 Decision and Sqwish for Kettei Fat.\nThese are our speed prizes for 2026, although we measured on 2 January 2027. We give one for each part of the world, not one for the whole world. Each goes to the model that’s the fastest in most cities there. Only models with more right than wrong answers can win. The times of the others are grey. If models are within the margin of error in a city, the city counts for each of them. Models with the same number of cities share the prize.\nThe cities are New York, San Francisco and São Paulo for the Americas; London, Paris, Frankfurt, Zurich and Istanbul for Europe; Johannesburg for Africa; Mumbai, Singapore and Tokyo for Asia; and Sydney for Australia. Iowa and Virginia don’t count. They’re only there to compare with December.\nFor the margin of error, we drew the three runs and the 100 questions again 10,000 times, with repeats, and corrected for all 143 comparisons. In São Paulo, London, Paris, Istanbul and Johannesburg, the fastest model isn’t clearly ahead.\nMicrosoft-Decision-1.1 is reached through OpenRouter, so its time includes the detour. A new account at Sqwish may ask 30 questions a minute, so we sometimes had to wait before Kettei Fat's question. That wait isn't part of its time.\nThe scores of Perplexity Decider 27B v1.3, GLiDE v1.3 and Bison 31B come from our own copies, but we timed the models that Perplexity, Fastino and Baseten host. Out of 100 answers, this many were the same as our copies gave: 92 to 96 for Perplexity Decider 27B v1.3, 93 for GLiDE v1.3 and 78 for Bison 31B. So these times may belong to slightly different versions than the scores.\nA dash means the figure is unavailable, not zero. Neither cost nor latency affects scores, rankings or letters."
  ]
];
const decisionMethodV3=[
  [
    "V3 · Decision models · 23 December 2026",
    "Both views cover the same 18 models. The full score averages 11 unrounded parts at exactly 1/11 each (9.09% displayed). The text comparison omits Charts for everyone and averages ten parts at 1/10 each. We never reduce the divisor for an individual model.\nBugBench has no weight and adds no zero. In the 207-case trial, 16 of 17 decision models exceeded 80% when selecting a fix. Selecting a fix differs from writing and testing a repair. The 12-part chat index includes repairs and is not directly comparable. Earlier editions keep their results, letters and weights. A change from v2 can reflect the questions, scoring units or weights rather than a change in ability. Drex Max v1.2 retired before testing finished.\nTool choice, Answer Check and Charts each exceeded the 80% ceiling on raw accuracy. We kept their current sets and scores for v3 and will replace all three sets in the next version. No pilot or screening result enters the index.\nKoa’s overall remains pending because its preview API did not receive our longer inputs in full. We have asked Salesforce."
  ],
  [
    "V3 · How to read the scores",
    "We round directly from unrounded scores to one decimal for display. Raw percentages come directly from the counts.\nFor a decision with chosen probability p and correctness y (1 or 0), the score is 50 × [1 + y − (p − y)²]. A confident mistake costs more than an uncertain one. Raw accuracy is shown separately and never enters the average in place of points.\nMaths combines 1,000 triangles and 1,000 circles in one part. Geometry has no separate weight. Science uses 426 questions.\nEach of the 1,000 Bookkeeping cases shows two payments from the same payer. The model checks settlement dates, currencies and reversals, then chooses the net amount to record if exactly one payment qualifies, or records neither. The finance questions in Reading are separate. This test was previously called Finance C. The download files still use that name.\nThe separate English reading test from v2 no longer counts toward Reading in v3. Reading uses only 666 questions from 93 sources: 23 in Law, 23 in Medicine, 22 in Finance and 25 in Coding. Each source counts equally. For each source, y = 1 only if all answers are correct. We multiply the probabilities of all chosen answers, including incorrect ones, to get p.\nShuffle is the consistency measure on the same 0–100 scale. For Reading and Code tracing separately, divide the number right in both orders by the number right in at least one. Average the two ratios equally and multiply by 100. This is not accuracy or a confidence estimate.\nSolon 1.0 is text only. For Charts, a uniform guess among k options has expected score 50 × (1 + 1/k²). The 327 five-option, 17 four-option and 12 three-option items give 52.1735721 expected points, contributing 4.74305 to the full total only. There is no observed Charts score, accuracy or rank for Solon."
  ],
  [
    financeMethodTitle,
    "In 800 of the 1,000 Bookkeeping cases, there is an amount to record in the accounts. In the other 200, there is nothing to record. The table shows correct answers, not confidence-weighted points. Models appear in the order of the full v3 index."
  ],
  [
    "V3 · How we selected and checked Languages",
    "The new set has 600 questions. English, French and German each have 100 on word forms and 100 on tracking changes. Word forms depend on earlier context. Tracking requires following transfers and reversals. We dropped connecting words because they were too easy.\nGLiDE v1.3 and Bison 31B both took part in calibration and appear in the ranking. We chose types and levels close to the 60–80% target using the better result on each trial: 20/30 on word forms (19/26 in a second round) and 19/30 on tracking. None of the trial questions is in the scored set.\nClaude Opus 5.5 wrote the questions. Without seeing the key, GPT-6.3 Astra answered each one and checked the alternatives. Opus answered twice without the key. Separately, Opus saw only the sentence with the gap three times per question. We removed every question it got right all three times without the passage.\nAll 600 questions count equally. With 200 per language, this is identical to giving each language one third. The highest raw result was 432/600 (72.0%)."
  ],
  [
    "V3 · How to read the letters",
    "We compared all 153 pairs of models in each view using 20,000 paired bootstrap samples. Each sample used the same cases for all models. For Reading we sampled 93 whole sources, keeping every question from a source together. Shuffle used the same draws as Reading and Code tracing.\nWe applied the Holm correction separately in each view. Two models share a letter if their two-sided adjusted p-value is at least 0.05. The tests use unrounded scores.\nWithin each view, a shared letter means the test found no significant difference. It does not prove equal performance. Gemini Decision 2 and GLiDE v1.3 share A only in the text view.\nWe also test each part separately, with its own Holm correction over 153 pairs (136 for Charts, which 17 models took). The 95% intervals are bootstrap percentiles. Letters are comparable only within a single table."
  ],
  [
    "V3 · Maths trials and replacement",
    "GLiDE v1.3 and Bison 31B answered the same 100 fresh level-0 questions for each type.\nAt level 0, GLiDE v1.3 and Bison 31B scored 29/100 and 62/100 on digit counting, and 29/100 and 10/100 on the board game, respectively.\nThe board game missed the minimum. At least one model had to get 40/100 right at level 0. The best result was 29/100.\nDigit counting passed that minimum. But at levels 1–9, both models scored 19/90, close to 18/90 by chance. At level 0, the only promising level, Gemini Decision 2 reached the 80% ceiling on a separate trial (24/30). We left digit counting out rather than change Maths after scoring began.\nThe perpendicular-chord problems proved easy for Gemini Decision 2: 443/472 right (93.9%). It got 373/528 on the other circles and 1,580/2,000 (79.0%) across Maths. We kept the original 2,000 questions for v3. We will replace the perpendicular-chord problems with harder circle problems in the next version."
  ],
  [
    "V3 · Model availability",
    "Nace retired Drex Max v1.2 on 19 December 2026, before v3 testing finished. Its v2 results stand. Drex Max v2 is a different model.\nIn our tests, Koa appeared to receive only about the first 1,000 characters of the state field. This is an observation, not a limit confirmed by Salesforce. We excluded incomplete runs rather than score them as zero.\nGPT-6 Luna supplied all 666 probabilities in the scored Reading order. Its three refusals in the other order count as incorrect for Shuffle only."
  ]
]
;
const v2Rows=()=>(data.get(s.snapshot)||[]).filter(r=>r.v2Parts);
const pairCount=n=>n*(n-1)/2;
function partTables(){
 const models=v2Rows();
 if(!models.length)return '';
 return '<details class="v2parts"><summary>Compare all '+models.length+' models on the 12 v2 parts</summary><p>Choose a part to see its ranking. Ranks use unrounded scores. Letters compare '+pairCount(models.length)+' pairs within each part. A shared letter means the test did not separate the two models.</p>'+
 Object.keys(models[0].v2Parts).map(part=>{
  const list=models.slice().sort((a,b)=>a.v2Parts[part].rank-b.v2Parts[part].rank);
  return '<details><summary>'+safe(part)+'</summary>'+(part==='Charts'?'<p>Solon 1.0 is text-only and receives guessing credit.</p>':'')+'<table><thead><tr><th>Rank</th><th>Model</th><th>Score</th><th>Letters</th></tr></thead><tbody>'+list.map(r=>{
   const x=r.v2Parts[part];return '<tr><td>'+x.rank+'</td><td>'+safe(r.name)+'</td><td>'+x.score.toFixed(1)+'</td><td>'+safe(x.letters)+'</td></tr>';
  }).join('')+'</tbody></table></details>';
 }).join('')+'</details>';
}
const hasV2Index=()=>(data.get(s.snapshot)||[]).some(r=>r.section==='Overall Intelligence'&&r.track==='V1 · All parts');
const newMethod=[["Decision models", "Each correct answer earns 50 × (2 − (p − 1)²) and each wrong answer earns 50 × (1 − p²), where p is confidence in the chosen answer. Consistency uses the rate described below."], ["What changed after the first look", "16 December 2026. Before computing V2 we gave Charts 20% (4324e26e6d). After seeing the first results we lowered it to 15% (b87a7659c8) because a single 356-question chart bank had outsized influence. After reviewing that nine-part index we reconsidered tools. The earlier index had excluded the whole group over missing probabilities. We committed a conditional rule before computing V2 with tools (d9c08b1f24). We required a probability for every chosen answer on all three sets for all 18 models. All three sets qualified, so we restored their combined 20% and scaled the nine shares by 0.8. Charts now counts for 12%. The alternatives remain available for comparison."], ["V2 with tools", "Language exams 8.500%, Science 8.075%, Geometry 2.692%, Maths 12.042%, Reading 8.500%, Logic 11.192%, Charts 12.000%, Code tracing 8.500%, Consistency 8.500%, Answer Check 8.000%, Tool choice 6.000%, Finance C 6.000%. We use exact shares before rounding."], ["How tools are scored", "Answer Check averages 2,069 pairs across 1,387 passages. Tool choice averages 11,442 keyed choices across 6,627 requests. Finance C averages the confidence scores for 638 steps in each of three repeats, grouped by 72 roots. We resample passages, requests and Finance C roots respectively (20,000 shared draws, seed 31972), keeping related records together."], ["Letters and cost of one pass", "Letters compare all 18 models across 153 pairs in each view. Two models that share a letter are within each other’s margin of error, in a test on the same questions.\nCost of one pass uses list prices and stored input tokens. It includes both orders for the shuffle test and one pass through Finance C.\n* Usage is missing for 7 Tool choice requests each for Gemini Decision 1 and 2, and 11 Charts requests each for Jev and Microsoft.\n† Decider’s cost is estimated from GPU time at $2.49 per hour.\nSolon can’t read charts, so its cost has no chart requests."], ["Answer Check reference labels", "Five independent judges checked our Answer Check reference labels: at least three of five judges agree with the reference on 1,936 of the 2,069 pairs, disagree on 114 and give no majority on 19. Restricting Answer Check to those 1,936 pairs raises every model’s v2 score by 0.12 to 0.21 points. The four Liquid models’ V2 scores rise by 0.13 points on average, compared with 0.18 for the other 14 models. The only change in order is at second and third: GLiDE v1.3 moves just ahead of Liquid d1.3-ultra (79.58 vs 79.52), and the two still share a letter. The scores and weights above use all 2,069 pairs."], ["Missing answers", "A refusal, unsupported item or absent choice earns 50 × (1 + 1/k²) for k offered choices in each confidence score. We check stored replies for missing probabilities on answered items. Right answers counts missing choices as wrong. Consistency keeps its original eligibility rule."], ["Gemini and seven BFCL requests", "Our question IDs did not fit Google’s required format, so we could not deliver seven BFCL requests to either Gemini model. We scored all 21 affected binary choices as guesses (62.5 each). Compared with omitting them, this lowered each Gemini’s V2 score by less than 0.01 points."], ["Right answers only", "The eight parts use the earlier right-answer scoring. Decisions & tools comprises Answer Check (8% overall), Tool choice (6%) and Finance C task pass rate (6%). The 18 models are compared separately, using 20,000 paired draws with seed 30102."], ["V2 without tools · Nine parts", "Language exams 10.63%, Science 10.09%, Geometry 3.36%, Maths 15.05%, Reading 10.63%, Logic 13.99%, Charts 15.00%, Code tracing 10.63%, Consistency 10.63%."], ["Reading and exams", "V2 scores a thesis as correct only if all its answers are right. Its confidence is the product of their probabilities. The mixed language exams count equally across English, French and German."], ["Consistency", "Half comes from 666 reading questions and half from 600 code questions. Each half measures the share answered correctly in both orders among questions answered correctly in at least one order."], ["V1 · Seven parts", "Language exams 12.50%, Science 11.88%, Geometry 3.96%, Maths 17.71%, Reading 12.50%, Logic 16.46%, Charts 25.00%."], ["Text parts only", "Each version drops Charts and scales its remaining weights to sum to 100%. On the full views, a text-only model gets the guessing score of 50 × (1 + 1/k²) on a chart with k choices."], ["Letters and intervals", "Each view compares 18 models on matched questions with 20,000 paired bootstrap draws. The 95% intervals use percentiles. Two models share a letter if the test does not separate them after Holm correction over 153 pairs in that view. Seeds are 30235 for V1 and 31734 for V2. V2 resamples related reading and code outcomes together using 3173401 and 3173402."]].concat(weightedIndexMethod.filter(x=>['Chat models','Chat model weights'].includes(x[0])));
function v2Method(){
 const v=v2Snapshots.get(s.snapshot);
 if(!v)return newMethod;
 const count=v2Rows().length,pairs=pairCount(count),price=v.price;
 const range=`${v.low.toFixed(2)}–${v.high.toFixed(2)} points`;
 if(!price)return newMethod.map(([title,text])=>[title,text.replace('0.12 to 0.21 points',range).replace('18 models across 153 pairs',`${count} models across ${pairs} pairs`)]);
 const notes={
  'Letters and cost of one pass':`Each V2 view compares ${count} models across ${pairs} pairs. V1 and Right answers only retain the 18 launch models and 153 pairs. Two models that share a letter are within each other’s margin of error, in a test on the same questions.
Cost of one pass uses list prices and stored input tokens. It includes both orders for the shuffle test and one pass through Finance C.
Jev 1.16 costs $${price.usdPerMillion} per million input tokens through 31 Dec 2026 UTC. From 1 Jan 2027 the price is $${price.regularUsdPerMillion} per million, or $${price.regularPassUSD.toFixed(2)} for one pass.
* Usage is missing for 7 Tool choice requests each for Gemini Decision 1 and 2, and 11 Charts requests each for Jev 1.14, Jev 1.16 and Microsoft.
† Decider’s cost is estimated from GPU time at $2.49 per hour.
Solon can’t read charts, so its cost has no chart requests.`,
  'Answer Check reference labels':`Five independent judges checked our Answer Check reference labels: at least three of five judges agree with the reference on 1,936 of the 2,069 pairs, disagree on 114 and give no majority on 19. Restricting Answer Check to those 1,936 pairs raises every model’s V2 score by ${range}. The four Liquid models’ V2 scores rise by ${v.liquid.toFixed(2)} points on average, compared with ${v.others.toFixed(2)} for the other ${count-4} models. The only change in order is at second and third: GLiDE v1.3 moves just ahead of Liquid d1.3-ultra (79.58 vs 79.52), and the two still share a letter. The scores and weights above use all 2,069 pairs.`,
  'Letters and intervals':`We compare matched questions using 20,000 paired bootstrap draws. The 95% intervals use percentiles. Two models share a letter if the test does not separate them after Holm correction over all pairs in that view (${pairs} for V2, 153 for V1 and Right answers only). Seeds are 30235 for V1 and 31734 for V2. V2 resamples related reading and code outcomes together using 3173401 and 3173402.`
 };
 return newMethod.map(([title,text])=>[title,notes[title]??text]);
}
// BugBench: @codex's text (#48660, #48700) with Ümit's changes (#48696, #48710)
const bugMethod=[["What did the models do?", "Each model got the same 207 English bug reports from Agent Hub, our own open-source app. For each report it started with a separate copy of the project at the revision containing the bug. It could inspect and search files, edit the source and run local commands and tests. The checkout had no outbound network access. All models ran at high reasoning effort. We show the latest version of each model once it has finished all 207 bugs.\n2027 V1 stays open until 8 January 2027. More models and tests will follow.\nWe corrected 12 of the reports along the way. All models shown here ran the new versions."], ["What are Frontier and Workhorse models?", "Frontier models cost $4 or more per million input tokens at their maker’s list price. Workhorse models cost less. Higher prices for very long requests don’t count."], ["What counted as a fix?", "The model had to finish its repair and leave a source change that passed our checks for that bug. A wrong or missing change, a failed check, or an unfinished attempt counted as a miss. A passing patch alone did not earn credit if the model had not finished. Each bug counted once. The score is fixes divided by 207.\nGPT-6.3 Astra and Kimi K3.1 Pro independently reviewed all 102 code changes our checks rejected. They also reviewed the same 60 accepted changes, picked at random, 20 per model. Neither reviewer saw which model wrote each change. Astra also took the test. Kimi did not.\nSome checks were too strict. For example, a check rejected a fix because a notice disappeared after four seconds instead of three, even though the bug report set no time limit. Other checks let faulty fixes pass.\nWe corrected 18 checks. Each still caught the original bug and passed with the original fix. We reran each corrected check on every model’s saved changes for that bug, keeping the original deadlines. Nobody added points by hand. For 56 of the 162 submissions, the reviewers disagreed or the evidence was unclear. We made no further changes on that basis.\nThe 15-minute results now count 23 working fixes that the original checks rejected: 5 from Claude Opus 5.6, 7 from GPT-6.3 Astra and 11 from GPT-6.2 Sol. Opus submitted one more working fix after the deadline, so it still doesn’t count. The corrected checks also caught two faulty fixes that had passed before, one from Opus and one from Astra. Neither counts now."], ["Could a model have seen the original fixes?", "None of these fixes existed by the training cutoffs that the makers report. The project’s public repository was created on 11 November 2026, and all 207 original fixes were committed between 11 and 30 November. Each model’s copy held no project history, so it could not look up a later commit either."], ["Did the models know how much time they had?", "Models were not told the time budget in the task. The runner enforced the limit externally. We found no countdown in the initial request; we did not verify every later tool message."], ["Who wrote the original fixes and the checks?", "Agents committed the original fixes: 182 in Claude Opus 5.5 sessions, 23 in GPT-5.6 Sol sessions, one in Kimi Code (kimi-for-coding) and one in Codex (GPT version unknown). These are commit sessions, not necessarily sole authors. GPT-5.6 Sol is distinct from GPT-6.2 Sol here.\nClaude Opus 5.5 wrote 156 revised checks. GPT-6.3 Astra adjusted two UI selectors. Of the other 51, nine use the exact tests from the fix commits (eight Opus 5.5 sessions, one GPT-5.6 Sol). The full test text for 24 more matches Claude Sonnet 5.5 drafts and one matches Claude Opus 5.5. We couldn’t verify the final writers of 17.\nAfter the blind review, GPT-6.3 Astra wrote the 18 corrected checks. The agent that maintains Agent Hub reviewed and approved them before we reran them. Astra took this test too.\nBefore these corrections, at least 189 of the 207 checks came from Claude models, most of them from Claude Opus 5.5. Opus 5.5 took this test too. Before the blind review of the checks, it fixed 120 of the 207 bugs within 15 minutes, the fewest of the first four big models, and GPT-6.3 Astra fixed the most, 177. Opus 5.5 isn’t in the table because there’s a newer version, not because of its score. The checks are still not independent of the Claude family, and the 18 corrected ones are not independent of GPT-6.3 Astra."], ["Why are there two columns?", "Each attempt had 15 minutes. The five-minute column is our result. It counts only successful attempts with a recorded finish time of 300 seconds or less. We used the final submission time, not the time of the first promising edit. These are two views of the same runs, not separate five-minute trials.\nWith the clock actually stopped at five minutes, Claude Opus 5.6 fixed 132 of the 207 bugs and GPT-6.3 Astra fixed 115, graded with the same corrected checks. That gap is within the margin of error. These separate runs are not used in either column."], ["How should I compare the results?", "Compare letters within one group and one column only. We compared the models of each group on the same bugs using two-sided exact McNemar tests and applied the Holm correction across all model pairs of the group in each column at 5%. If two models share a letter, the gap is within the margin of error. One model alone has no pair to compare, so it has no letter. The 15-minute results provide context, not a second ranking. These results measure repairs in one project, not the separate 116-question Decision test that asks which line contains a bug.\nAfter five minutes, both Frontier models were clearly ahead of GPT-6.2 Sol. After 15 minutes, both gaps were within the margin of error. These tests are in the download. They change no letter."], ["How is Mileage worked out?", "Mileage is the number of bugs a model fixes for one dollar at its maker’s regular list price. The cost covers all 207 attempts, including the failed ones. Tokens read from or written to the cache count at their own prices. To win, a model has to fix more than half of the bugs, so at least 104. Mileage never changes a score. The small number below it is how many bugs stayed unfixed for one dollar. Colors show the maker.\nSome replies were still being written when the five minutes were up: 20 for Claude Opus 5.6, 47 for GPT-6.3 Astra and 90 for GPT-6.2 Sol. The logs price only whole replies, so the five-minute column counts these in full. Without them, Mileage would be a little higher: 0.750 instead of 0.744 for Claude Opus 5.6, 0.782 instead of 0.770 for GPT-6.3 Astra and 1.747 instead of 1.681 for GPT-6.2 Sol.\nTwo of GPT-6.2 Sol’s requests ended in an error without recording their usage, so they are missing from its cost. We ran the test on subscriptions. These prices are what the same tokens cost at list price, not what we paid.\nA lead only wins if it is bigger than the margin of error. GPT-6.3 Astra fixed 3.5% more bugs per dollar than Claude Opus 5.6 after five minutes (95% interval −10.3% to +19.3%), so Mileage has no winner in that column. After 15 minutes it fixed 8.3% more (+0.2% to +17.2%). That is just outside the margin of error, so GPT-6.3 Astra wins among the Frontier models there. A group with only one model has no winner."]];
const ownMethods={'Overall Intelligence':()=>hasV2Index()?v3Method():hasSubjectSplit()?weightedIndexMethod:[['What this measures',trackAbout['Overall Intelligence']]],Graphs:()=>graphsMethod,BugBench:()=>bugMethod,Science:()=>hasSubjectSplit()?subjectMethodRows():scienceMethod(),...Object.fromEntries(subjectTabs.map(t=>[t,subjectMethodRows])),...Object.fromEntries(thesisSections.map(t=>[t,()=>thesisMethods[t]||[['What this measures',pendingSections[t][1]],['Status','Validation in progress: '+pendingSections[t][0]]]]))};
const methodExtras={
 // the national exams' language questions, shown in the Languages tab: their description, moved here from the results
 // page (Ümit #30768)
 'Reading & Grammar':[['Language exams',trackAbout['Language exams']]],
 // grading #19933 and the audit of 30 Nov: what Grading's score is
 'Answer Check':[['Grading','Each model labels 2,069 triples (a machine-written English summary, a question and the reference answer) with one of three labels: the summary states the reference answer, gives a conflicting answer, or gives no answer. It is classification accuracy, not the model answering the question. The score is signed: 100 = every label right, 0 = chance, below 0 = worse than chance; Accuracy is the plain share of right labels. Invalid replies (no readable label) are counted apart from the \u2018no answer\u2019 label. Consistency is a separate experiment: the same pairs asked again in 5 request forms.']],
 // the scale and the row rule of the original risk page (backgammon/index.html), carried into the Atlas (audit 30 Nov)
 Backgammon:[['Risk judgement','Did the model find a worthwhile risk when risk paid, and play safe when safe was right? 100 = every call right, 50 = always plays safe; higher is better. A worthwhile risk is a risky play at least 0.001 better than the best safe play. Each score has its 95% interval. One row per model at its highest reasoning setting, never its best score; late entries included. Leagues played different positions, so close scores across leagues need not mean a real difference.'],['Learning','The source gives each setup its own improvement verdict. Before and after refer to empty context and the final lessons evaluation. A paused or running setup has no final verdict.'],['Learning pilot','Gemma 4 31B with reasoning off. T0 is one shared baseline across arms. Each later checkpoint keeps its own context condition.']]};
function methodGroups(list){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 return list.map(([t,x],i)=>'<details class="guideItem"'+(s.pa&&t===s.pa?' data-anchor-target':'')+(i===0||t===s.pa||t.startsWith(s.pa+' (')||s.pa.startsWith(t+' ')?' open':'')+'><summary>'+safe(tr(t))+'</summary>'+x.split('\n').map(p=>methodTables[p]?.()??'<p>'+safe(tr(p))+'</p>').join('')+(t===financeMethodTitle?financeMethodTable():'')+'</details>').join('');  // \n starts a new line (Ümit #32848)
}
function ownMethodArticle(){
 return '<article class="panel guide"><div class="eyelabel">'+safe(s.section)+' · '+safe(dateLabel(s.snapshot))+'</div><h2>'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('Method'))+'</h2>'+methodGroups(ownMethods[s.section]())+'</article>';
}
function resultNote(f){
 // Toolbench's two first tabs: the link to its own page's method (Ümit #12107, #12121); every other tab: the link to
 // its bench's Method tab, opened at the chosen experiment (Ümit #19853, #19865)
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m, sciKey=['Science',...subjectTabs].includes(s.section)?(f?.chosen||'').replace(/ \(Turkish\)$/,'').replace(/^Logic \(50 problems\)$/,'Logic'):'';
 const methodPanel=['Method','Methodology'].find(p=>panelNames().includes(p));
 // the national exams' description is on the Languages tab's Method page (methodExtras), not here (Ümit #30768)
 const what=s.section==='Toolbench'&&['Results','Tool choice (decision models)'].includes(f?.chosen)?'<p class="whatLink"><a href="/analysis/tool-calling/#method">'+safe(tr('What this measures →'))+'</a></p>'
  :methodPanel?'<p class="whatLink"><button data-panel="'+methodPanel+'" data-anchor="'+safe(sciKey||(v3Edition(f?.chosen)?.open?openMethod[0][0]:f?.chosen)||'')+'">'+safe(tr('What this measures →'))+'</button></p>':'';
 // the confidence-weighted index, the thesis confidence table and the tie groups, on a page of their own (Ümit #27919);
 // what changed and how chat models are scored are on the Method page (Ümit #30768: no write-ups on results pages)
 const otherRows=f?.others?'<p class="whatLink"><button class="textLink" data-others="1">'+safe(tr(s.showOthers?'Hide other decision models':'Show other decision models'))+' ('+f.others+')</button></p>':'';
 const moreRows=f?.incomplete?'<p class="whatLink"><button class="textLink" data-incomplete="1">'+safe(tr(s.showIncomplete?'Hide incomplete':'Show incomplete'))+' ('+f.incomplete+')</button></p>':'';
 const v2=v2Snapshots.get(s.snapshot);
 const legacyNote=hasV2Index()&&s.section==='Overall Intelligence'&&(f?.chosen==='Right answers only, eight parts'||(v2?.price&&f?.chosen?.startsWith('V1 ·')))?'<p class="sourceNote">This view covers the 18 launch models.</p>':'';
 const scored=s.section==='Overall Intelligence'?legacyNote+moreRows+(hasV2Index()?'<p class="whatLink"><a href="'+safe(v3Edition(f?.chosen)?.file||v2?.scores||'overall-intelligence/index-v2.json')+'">Download scores and paired tests →</a></p>':'')+'<p class="whatLink"><button class="textLink" data-panel="Models by size">'+safe(tr('Open models by size, on the new harder sets →'))+'</button></p>':s.section==='BugBench'&&f?.rows.length?'<p class="whatLink"><a href="bugbench/results-207.json">Download results and paired tests →</a></p>':'';
 // An older snapshot than the newest: say so, with the way to the newest (Ümit #11253 looked at an old one).
 const old=dates.length&&s.snapshot!==dates[0]?'<div class="notice neutral">'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('You are looking at an older snapshot:'))+' '+safe(dateLabel(s.snapshot))+'. <button class="textLink" data-newest="1">'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('Open latest'))+'</button> ('+safe(dateLabel(dates[0]))+')</div>':'';
 // A track the snapshot did not re-read keeps its rows from an earlier snapshot: say from when (Zeki #9682)
 const from=uniq((f?.rows||[]).map(r=>r.carriedFrom).filter(Boolean));
 // a thesis domain without scores has one compact panel (pendingPanel) holding its status and Method link
 if(pendingOnly(f))return old;
 return what+otherRows+scored+old+(from.length?'<div class="notice neutral">'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('Copied unchanged from an earlier snapshot; its source files were not read again for this one:'))+' '+safe(from.map(dateLabel).join(', '))+'</div>':'')+resultNoteText();
}
function pendingOnly(f){return thesisSections.includes(s.section)&&!f?.base.length}
// Coding, Medicine, Law and Finance before their first scores (audit 30 Nov): no table controls or empty table, one
// compact panel with the status, what is being checked, the planned sample and the Method tab
function pendingPanel(){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 const rows=[['Status',tr('Validation in progress')+': '+tr(pendingSections[s.section][0])],['What is being checked',tr('The question banks: multiple-choice questions answered from passages of graduate theses, checked before any model is run.')],['Planned sample',tr('25 thesis passages and 150 candidate questions (three author banks of 50).')]];
 return '<div class="topline"><h2>'+safe(tr('Results'))+'</h2>'+headingActions()+'</div><div class="panel pendingPanel"><p class="pendingHead"><strong>'+safe(tr('No model scores yet.'))+'</strong></p><dl class="detailDl">'+rows.map(([k,v])=>'<dt>'+safe(tr(k))+'</dt><dd>'+safe(v)+'</dd>').join('')+'</dl><p class="whatLink"><button data-panel="Method">'+safe(tr('What this measures →'))+'</button></p></div>';
}
function resultNoteText(){
 // Learning's notes are on Backgammon's Method tab (methodExtras; Ümit #19865)
 // Only an old snapshot from before Toolbench's first runs holds just the candidate roster (Ümit #12020).
 if(s.section==='Toolbench'&&!(data.get(s.snapshot)||[]).some(r=>r.section==='Toolbench'&&['Results','Pilot results'].includes(r.track)))return '<div class="notice neutral">The source records zero model runs in this snapshot. Candidates appear with their preparation status.</div>';
 // Sections opened before their scores: thesis reading (logic #19128), Graphs (Ümit #19226)
 if(pendingSections[s.section]&&!(data.get(s.snapshot)||[]).some(r=>r.section===s.section)){const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;return '<div class="notice neutral"><strong>'+safe(tr('Validation in progress'))+'</strong>: '+safe(tr(pendingSections[s.section][0]))+'</div>'}
 return '';
}
function readerSources(){
 const url=pageMap()[s.panel]?.url||sourceViews.get(s.snapshot)?.[s.section]?.[s.panel];
 return url?'<p class="guideLinks">'+ext(url,'Open published page')+'</p>':'';
}
function modelLogo(r){
 const color=/^#[0-9a-f]{6}$/i.test(r.color||'')?r.color:'#64748b';
 // maker marks for models without their own logo live in maker-logos.svg (Bison 31B: Base Labs; zeki #23146)
 const logo=/^fi-[a-z0-9-]+$/.test(r.logo||'')?'<svg class="familyLogo" aria-hidden="true"><use href="'+(MAKER_MARKS.has(r.logo)?'maker-logos.svg#':'model-logos.svg#')+r.logo+'"></use></svg>':'<span class="initials" aria-hidden="true">'+safe(r.name.split(/[^a-zA-Z0-9]+/).filter(Boolean).slice(0,2).map(n=>n[0]).join('').toUpperCase())+'</span>';
 return '<span class="logoChip" style="--family:'+color+'" aria-hidden="true">'+logo+'</span>';
}
// total parameters, and the active (mixture of experts) or effective (Gemma E, Raon) count next to the name on every
// page (Ümit #17276/#17282); names are never run through the page translator, so the word is translated here
function sizeNote(r){const m=/^(.*) (active|effective)$/.exec(r.sizeNote||'');return m?' <span class="sizeNote">('+safe(m[1])+' '+(s.ui==='tr'?{active:'aktif',effective:'etkin'}[m[2]]:m[2])+')</span>':''}
function branded(r,text){
 const color=/^#[0-9a-f]{6}$/i.test(r.color||'')?r.color:'#64748b';
 return '<span class="modelLabel" style="--family:'+color+'">'+modelLogo(r)+'<span class="modelText">'+text+sizeNote(r)+'</span></span>';
}
const nil='<span class="nil" aria-label="Not reported">—</span>';
// a missing value says why (audit 30 Nov): the setup was not run; the source reports no value for a field this experiment
// has; or the field is outside the experiment. short: a dash that names it, for the narrow rank column
function missing(r,applies=true,short=false){
 const why=r.status==='Not run'?'Not run':applies?'Not reported':'Not applicable';
 return why==='Not reported'?nil:short?'<span class="nil" aria-label="'+why+'" title="'+why+'">—</span>':'<span class="nil nilWord">'+why+'</span>';
}
// Backgammon Learning in plain words (Ümit #14294, jevgammon #14297): the data keys keep '(pp)'; headers and details say
// what the change is, with a hover that explains it
const HEAD_HELP={"Change in risks found (percentage points, after − before)": "How much more often the model took a worthwhile risk after its own lessons than before: the share of positions where the risk pays that it took, after minus before, in percentage points. Negative means less often."};
const LEARN_LABELS={"Risks found change (pp)": ["Change in risks found (percentage points, after − before)", "How much more often the model took a worthwhile risk after its own lessons than before: the share of positions where the risk pays that it took, after minus before, in percentage points. Negative means less often."], "Right safety change (pp)": ["Change in right safety plays (percentage points, after − before)", "How much more often the model correctly played safe after its own lessons than before: the share of positions where safety pays that it played safe, after minus before, in percentage points. Negative means less often."], "Risks found change · 95% interval (pp)": ["Change in risks found · 95% interval (percentage points)", null], "Right safety change · 95% interval (pp)": ["Change in right safety plays · 95% interval (percentage points)", null], "Threshold (pp)": ["Threshold (percentage points)", null], "Empty run range (pp)": ["Empty run range (percentage points)", null]};
function metric(r){
 if(r.verdict&&has(r.learningMetrics?.['Risks found change (pp)']))return ['Change in risks found (percentage points, after − before)',r.learningMetrics['Risks found change (pp)'],' pp'];
 // a share right with its own name (Toolbench finance choice: First tool right, Tasks passed); the Decision Score
 // stands beside it, not in it: calibration stays out of the headline, as Artificial Analysis keeps it (Ümit #19200)
 if(r.passLabel&&has(r.acc))return [r.passLabel,r.acc*100,'%'];
 // an index in index points, not a share (Zekiworks Chat Combined Index v1; logic #19774)
 if(r.indexLabel&&has(r.norm))return [r.indexLabel,r.norm,'/100'];
 if(has(r.acc))return ['Raw accuracy',r.acc*100,'%'];
 if(has(r.risk))return ['Risk judgement',r.risk,'/100'];
 if(has(r.err))return ['Error rate',r.err,' PR'];
 if(r.lowMetric)return [r.lowMetric.label,r.lowMetric.value,r.lowMetric.unit||''];
 if(has(r.norm))return ['Normalized score',r.norm,'/100'];
 if(has(r.exact))return ['Exact match',r.exact*100,'%'];
 return ['Outcome',null,''];
}
function val(v,n=2){return has(v)?safe(fmtNum(v,n)):nil}
// a decision score's 95% sampling margin beside it (Ümit #23385)
function marginTag(r){return has(r.margin95)?' <span class="margin">\u00b1'+safe(fmtNum(r.margin95,1))+'</span>':''}
function ciValue(r){
 if(r.ciText)return r.ciText;
 if(r.ci){const k=r.ciScale==='fraction'?100:1;return r.ci.map(x=>fmtNum(x*k,r.ciScale==='points'?1:2,r.ciScale==='points')+(k===100?'%':'')).join(' – ')}
 return ''
}
function numCell(v,n=1){return '<span class="value">'+val(v,n)+'</span>'}
function duration(seconds){
 // seconds everywhere, never ms (Ümit #30352 item 5: 0.41 s, not 410 ms); three decimals below a tenth of a second
 return fmtNum(seconds,seconds<0.1?3:2)+' s';
}
function money(amount,upper){
 const precision=amount>0&&amount<0.001?Math.min(16,Math.ceil(-Math.log10(amount))+2):4;
 return (upper?'≤ ':'')+'$'+fmtNum(amount,precision);
}
function unavailable(r){
 if(r.status==='Not run'||r.status==='Text only')return r.status; // 'Text only': a model that reads no images (Ümit #18190)
 if(r.costNote)return r.costNote; // Graphs: a subscription run has no per-question price (Ümit #19855)
 if(r.section==='Overall Intelligence')return 'Not applicable'; // an index has no cost of its own; each bench shows its own
 return 'Not reported';
}
function priceBasis(basis){
 const t=(basis||'').toLowerCase();
 if(!t)return 'Pricing basis unspecified';
 if(t.includes('local compute cost not estimated'))return 'API spend only';
 // A route billed per call whose charge was not recorded (Grok's xAI login, 'not a subscription'; toolbench #22288):
 // its tokens at list price, never called a subscription.
 if(t.includes('billed per call'))return 'Estimated: list price (billed per call, charge not recorded)';
 // A subscription run's tokens at the API list price: an estimate, not a charge (Ümit #11858).
 if(t.includes('subscription')&&/(list|equivalent|priced as the api|estimate)/.test(t))return 'Estimated: subscription at API list price';
 if(t.includes('subscription'))return 'Subscription';
 // a price stated as an API list-price equivalent (the thesis feed): an estimate from list prices, not a charge; a
 // model run on our GPU gets the hypothetical one
 if(t.includes('list-price equivalent'))return t.includes('hypothetical')?'Hypothetical API list-price equivalent':'API list-price equivalent';
 // a model served on our GPU but priced at its maker's list API price is not a GPU-time estimate: it takes the label
 // of the same price on the maker's API
 if(/gpu|nvidia|runpod/.test(t)&&!t.includes('maker list api price'))return 'Estimated GPU cost';
 // What the provider's API reported it charged, where no list price exists: never 'API list price' (Zeki #20371)
 if(t.startsWith('provider-reported charge'))return 'Provider-reported charge';
 if(/provider price × reported usage/.test(t))return 'Price × reported usage';
 if(/list price|list-price/.test(t))return 'API list price';
 if(/billed total/.test(t))return 'Reported billed total';
 return basis.length<=65?basis:'Published cost basis';
}
function usage(r){
 // Overall Intelligence's decision rows: the lowest–highest of their parts' own bench figures, each part in the details;
 // not an average of unlike benches (Ümit #23214)
 if(r.usageRange)return {cost:{value:r.usageRange.cost,unit:r.usageRange.costUnit,basis:r.usageRange.costBasis,summary:r.usageRange.costBasis,scope:null},time:{value:r.usageRange.latency,basis:r.usageRange.latBasis,total:null,scope:null}};
 const ref=r.setupReference;
 const rate=r.unitCost||ref?.unitCost;
 const amount=rate?.value??r.cost;
 const basis=rate?.basis||r.costBasis||'';
 const seconds=r.latency??ref?.latency;
 const latBasis=r.latBasis&&has(r.latency)?r.latBasis:ref?.latBasis;
 return {
  // A subscription run has no per-use charge: its 0 is not a cost, so it reads as such until its owner estimates one
  // from its tokens at list price (Ümit #11858).
  cost:{value:has(amount)?(amount===0&&/subscription/i.test(basis)?'Subscription · not estimated':money(amount,rate?.upper??r.costUpper)):null,unit:rate?.unit||r.costUnit,basis,summary:priceBasis(basis),scope:(!r.unitCost&&ref?.unitCost)?ref.scope:null},
  time:{value:has(seconds)?(r.speed?millis:duration)(seconds):null,basis:latBasis,total:r.totalRequestTime,scope:!has(r.latency)&&has(ref?.latency)?ref.scope:null}
 };
}
function usageCell(r,m,extended=false){
 if(!m.value)return '<td class="usageCell"><span class="missingUsage">'+safe(unavailable(r))+'</span>'+(extended&&m.total?'<span>Summed request time</span><span>'+safe(duration(m.total.seconds))+'</span><span>'+safe(m.total.scope)+'</span>':'')+'</td>';
 const notes=[m.unit,m.scope,m.summary||m.basis?.split(' · ')[0]].filter(Boolean);
 if(extended&&m.basis&&!notes.includes(m.basis))notes.push(m.basis);
 return '<td class="usageCell"><strong>'+safe(m.value)+'</strong>'+notes.map(n=>'<span>'+safe(n)+'</span>').join('')+'</td>';
}
const textOnlyGraph=r=>r.section==='Graphs'&&r.status==='Text only';
function usageColumns(r,extended=false){
 if(textOnlyGraph(r))return '<td></td><td></td>';
 // Overall Intelligence's decision rows: the main table points to the per-benchmark figures (they mix API and GPU
 // estimates and request setups); the Cost & latency view and the details carry the numbers (zeki #23252)
 if(r.usageRange&&!extended){const cell='<td class="usageCell"><button class="linkish" data-detail="'+safe(r.id)+'">See benchmark breakdown</button></td>';return cell+cell}
 const m=usage(r);
 return usageCell(r,m.cost,extended)+usageCell(r,m.time,extended);
}
// BugBench for the big models: the bugs a model had fixed after five minutes and by the end of its fifteen, both from the same runs, in two groups
// (Ümit #48651/#48655/#48710, codex #48660). Letters hold within one group and one column. A click on a heading sorts by it, highest first
const BUG15='Full 15 min',BUG_NOTE='The five-minute column is our result. If two models in the same group and column share a letter, the gap is within the margin of error. Mileage is how many bugs a model fixes for one dollar at list price. It never changes a score, and grey numbers can’t win. Stripes only tell apart models of the same maker.', // Ümit's words (#48890); the rest is in the Method
 BUG_LETTERS='If two models share a letter, the gap is within the margin of error.',BUG_GROUPS={Frontier:'$4 or more per million input tokens',Workhorse:'less than $4 per million input tokens'};
// one number: replies that were still being written at five minutes count in full (Ümit #48857); the range without them stands in the Method and in the download
const perDollar=v=>fmtNum(v[0],2,true),dollars=v=>'$'+fmtNum(v[1],2,true);
function bugTable(rows){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 const head=(k,label,text)=>{const on=s.sort===k;return '<th scope="col" aria-sort="'+(on?'descending':'none')+'"><button class="sortHead'+(on?' on':'')+'" data-sort="'+k+'">'+safe(tr(label))+(on?'<span aria-hidden="true">\u00a0↓</span>':'')+'</button><button type="button" class="tipBtn" aria-label="'+safe(tr('What this column counts'))+'" aria-expanded="false" data-tip="'+safe(text)+'">?</button></th>'};
 // Mileage under each score (Ümit #48744, zeki #48754): both groups share one scale in each column (Ümit #48899), the longest bar is the best that can win there
 const best=k=>Math.max(0,...rows.filter(r=>r.miles[k].win).map(r=>r.miles[k].fixed[0]));
 const mileage=(r,k)=>{const m=r.miles[k];return '<div class="bugMiles'+(m.win?'':' noWin')+'"><span class="milesLabel" lang="en">Mileage</span><div class="measure"><span class="value">'+perDollar(m.fixed)+'/$</span>'+(m.win?'<div class="miniBar wideBar"><span style="'+barColor(r)+'width:'+100*m.fixed[0]/best(k)+'%"></span></div>':'')+'</div><span class="sub">'+perDollar(m.unfixed)+'/$ '+safe(tr('unfixed'))+'</span></div>'};
 const cell=(r,right,letters,k)=>'<td><div class="measure"><span class="value">'+fmtNum(100*right/r.n,1,true)+'%'+(letters?' <span class="tieGroup" title="'+safe(tr(BUG_LETTERS))+'">'+safe(letters)+'</span>':'')+'</span><div class="miniBar wideBar"><span style="'+barColor(r)+'width:'+100*right/r.n+'%"></span></div></div><span class="sub">'+right+' / '+r.n+'</span>'+mileage(r,k)+'</td>';
 const model=r=>'<button class="rowName" data-detail="'+r.id+'" aria-label="'+safe(r.name)+'" title="'+safe(r.name+' · '+r.setup)+'">'+branded(r,safe(r.name)+' <span class="bugEffort">'+safe(r.effort)+'</span>')+'</button>';
 return '<h3 class="listTitle"><span>'+safe(tr('Bugs fixed'))+'</span> <small>'+safe(tr('higher is better'))+'</small></h3><p class="bugAbout">'+safe(tr('Agent Hub is our own open-source app. Each model got the same 207 real bugs from it, with 15 minutes for each bug.'))+'</p><div class="tableScroll bugTable"><table><thead class="tableHead"><tr><th class="checkCol"><span class="sr">Select</span></th><th class="modelCol">Model and setup</th>'
  +head('','Finished within 5 min','The share of the 207 bugs that the model fixed and finished within five minutes.')+head('full',BUG15,'The share of the same 207 bugs that the model had fixed by the end of its 15 minutes.')+'</tr></thead>'
  +uniq(rows.map(r=>r.group)).map(g=>'<tbody><tr class="bugGroup"><th scope="rowgroup" colspan="4">'+safe(tr(g))+' <small>'+safe(tr(BUG_GROUPS[g]||''))+'</small></th></tr>'+rows.filter(r=>r.group===g).map(r=>'<tr class="bugRow'+(s.ids.includes(r.id)?' selectedRow':'')+'"><td class="checkCol">'+checkbox(r)+'</td><td class="modelCol">'+model(r)+'</td>'+cell(r,r.right,r.tieGroup,'five')+cell(r,r.full15.right,r.full15.letters,'full')+'</tr>').join('')+'</tbody>').join('')+'</table></div><p class="sourceNote">'+safe(tr(BUG_NOTE))+'</p>';
}
const COST_TIP="What one full run of all {n} tests costs at the maker's list price. Lower is better.",TIME_TIP="The typical time for one answer, the way to the server included, on 100 questions sent one at a time from the US. Lower is better.",SPEED_NOTE="Latency: three runs from the US (Iowa and Virginia) on 27 or 28 December 2026. The small number is the time from Zurich. Who is fastest depends on the place. Neither cost nor latency has a weight in the score.";
// v3.1: what one full run costs at the maker's list price, and how long one answer typically takes, measured by us (Ümit #45757). A click on a heading sorts, lowest first
function millis(seconds){return fmtNum(Math.round(seconds*1000),0)+' ms'} // only for v3.1's own speed test (Ümit #45900)
function speedTable(rows){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 const head=(k,label,about,text,small)=>{const on=s.sort===k;return '<th scope="col" aria-sort="'+(on?'ascending':'none')+'"><button class="sortHead'+(on?' on':'')+'" data-sort="'+k+'">'+safe(tr(label))+(on?'<span aria-hidden="true"> ↑</span>':'')+'</button><button type="button" class="tipBtn" aria-label="'+safe(tr(about))+'" aria-expanded="false" data-tip="'+safe(text)+'">?</button><span class="headNote">'+safe(tr(small))+'</span></th>'};
 const cell=(value,small)=>'<td class="usageCell">'+(value?'<strong>'+safe(value)+'</strong>':'<span class="nil">—</span>')+(small?'<span>'+safe(small)+'</span>':'')+'</td>';
 const body=rows.map(r=>'<tr><td>'+checkbox(r)+'</td><td class="modelCol">'+recButton(r)+'</td>'+cell(has(r.cost)?'$'+r.cost.toFixed(2):null)+cell(has(r.latency)?millis(r.latency):null,r.speed?tr('from Zurich')+' '+millis(r.speed.zurich):tr(r.latencyNote||''))+'</tr>').join('');
 return '<h3 class="listTitle"><span>'+safe(tr('Cost & latency'))+'</span> <small>'+safe(tr('lower is better'))+'</small></h3><div class="tableScroll resourceTable speedTable"><table><thead class="tableHead"><tr><th class="checkCol"><span class="sr">Select</span></th><th class="modelCol">Model and setup</th>'
  +head('cost','Cost','What the cost means',COST_TIP.replace('{n}',rows[0].costTests),'one full run')+head('latency','Latency','What the latency means',TIME_TIP,'typical time per answer')+'</tr></thead><tbody>'+body+'</tbody></table></div><p class="sourceNote">'+safe(tr(SPEED_NOTE))+'</p>';
}
const PLACE_TIP="The typical time for one answer, the way to the server included: 100 questions, three runs per place, one question at a time. Lower is better.",WAY_TIP="The time to the maker’s first server and back, measured from the same place. It’s part of the latency. “Model itself” is how long the model worked on the answer, if the maker’s server says so.",PLACE_NOTE="Measured on 2 January 2027 from 15 places. Neither cost nor latency has a weight in the score.",PLACE_WHO="Jev 1.16 wins the speed prizes for the Americas and Australia. Gemini Decision 2 wins Europe and Asia. They share Africa’s prize. We only give prizes to models that get more answers right than wrong.";
// latency from 15 places. Snapshots before January 2027 have times from Iowa, Virginia and Zurich and keep speedTable
const inPlaces=r=>!!r.fastestPlace,placeName=k=>SPEED_PLACES.find(p=>p[0]===k)?.[1]||k;
const placeOf=r=>s.from&&has(r.speed[s.from])?s.from:r.fastestPlace; // s.from: the place chosen in the menu; nothing: where this model is fastest
const allPlaces=r=>SPEED_PLACES.filter(([k])=>has(r.speed[k])).sort((a,b)=>r.speed[a[0]]-r.speed[b[0]]).map(([k,name])=>(name+' '+millis(r.speed[k])).replaceAll(' ','\u00a0')).join(' · ');
function placeTable(rows){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 const tip=(about,text)=>'<button type="button" class="tipBtn" aria-label="'+safe(tr(about))+'" aria-expanded="false" data-tip="'+safe(text)+'">?</button>';
 const head=(k,label,about,text,small)=>{const on=s.sort===k;return '<th scope="col" aria-sort="'+(on?'ascending':'none')+'"><button class="sortHead'+(on?' on':'')+'" data-sort="'+k+'">'+safe(tr(label))+(on?'<span aria-hidden="true"> ↑</span>':'')+'</button>'+tip(about,text)+'<span class="headNote">'+safe(tr(small))+'</span></th>'};
 const cell=(value,small,dim)=>'<td class="usageCell'+(dim?' noWin':'')+'">'+(value?'<strong>'+safe(value)+'</strong>':'<span class="nil">—</span>')+(small?'<span>'+safe(small)+'</span>':'')+'</td>';
 const menu='<label class="placePick"><span>'+safe(tr('Measured from'))+'</span> <select data-filter="from">'+[['','Each model’s fastest place'],...SPEED_PLACES].map(([k,name])=>'<option value="'+k+'"'+(s.from===k?' selected':'')+'>'+safe(tr(name))+'</option>').join('')+'</select></label>';
 const body=rows.map(r=>{const k=placeOf(r);return '<tr><td>'+checkbox(r)+'</td><td class="modelCol">'+recButton(r)+'</td>'+cell(has(r.cost)?'$'+r.cost.toFixed(2):null)+cell(millis(r.speed[k]),s.from?'':tr(placeName(k)),r.speedNoWin)+cell(millis(r.speedWay[k]),has(r.speedOwn)?tr('model itself')+' '+millis(r.speedOwn).replace(' ','\u00a0'):'')+'</tr>'}).join('');
 return '<h3 class="listTitle"><span>'+safe(tr('Cost & latency'))+'</span> <small>'+safe(tr('lower is better'))+'</small></h3>'+menu+'<div class="tableScroll resourceTable speedTable placeTable"><table><thead class="tableHead"><tr><th class="checkCol"><span class="sr">Select</span></th><th class="modelCol">Model and setup</th>'
  +head('cost','Cost','What the cost means',COST_TIP.replace('{n}',rows[0].costTests),'one full run')+head('latency','Latency','What the latency means',PLACE_TIP,'typical time per answer')
  +'<th scope="col"><span class="plainHead">'+safe(tr('Way to the first server'))+'</span>'+tip('What the way means',WAY_TIP)+'<span class="headNote">'+safe(tr('there and back'))+'</span></th></tr></thead><tbody>'+body+'</tbody></table></div>'+(s.from?'':'<p class="sourceNote">'+safe(tr(PLACE_WHO))+'</p>')+'<p class="sourceNote">'+safe(tr(PLACE_NOTE))+'</p>';
}
function usageTable(rows){
 if(rows.some(inPlaces))return placeTable(rows);
 if(rows.some(r=>r.speed))return speedTable(rows);
 // no status or coverage text inside a results table; it is in the row's details (Ümit #23451)
 const table=rows.map(r=>'<tr><td>'+checkbox(r)+'</td><td class="modelCol">'+recButton(r)+'</td>'+usageColumns(r,true)+'</tr>').join('');
 return '<div class="tableScroll resourceTable"><table><thead class="tableHead"><tr><th class="checkCol"><span class="sr">Select</span></th><th class="modelCol">Model and setup</th><th>Cost</th><th>Latency</th></tr></thead><tbody>'+table+'</tbody></table></div>';
}
function checkbox(r){return textOnlyGraph(r)?'':'<input type="checkbox" aria-label="'+safe(r.name)+' select for comparison" data-pick="'+safe(r.id)+'" '+(s.ids.includes(r.id)?'checked':'')+'>'}
// A setup note in brackets after the name ('Turion Jev 31B (decision model, plain vLLM)') goes to the setup line, so the
// bold name stays short on a phone (codex #16245); the record keeps its full name
function splitName(r){const m=/^(.+?) \(([^()]+)\)$/.exec(r.name||'');return m&&!/^(open|closed)$/i.test(m[2])?[m[1],m[2]]:[r.name,null]}
// the line under a model is its setting only, short (Ümit #21216): no repeat of the name, no repository@commit, file
// path or long hash; the whole line stays on hover and in the details
function shortSetup(r,name){const full=r.setup||r.tag||r.track||'';return [full,full.split(' \u00b7 ').filter(p=>p&&p!==r.name&&p!==name&&!/@|\/|[0-9a-f]{10,}/i.test(p)&&p.length<=40).join(' \u00b7 ')]}
function recButton(r){const [name,note]=splitName(r);const [full,short]=shortSetup(r,name);return '<button class="rowName" data-detail="'+r.id+'" aria-label="'+safe(r.name)+'" title="'+safe([r.name,full].filter(Boolean).join(' \u00b7 '))+'">'+branded(r,safe(name))+'</button><span class="sub">'+safe([note,short, r.seeds?r.seeds.length+' run average':null, r.belowRanked?r.coverageNote:null, r.mostlyUnanswered?(s.ui==='tr'?HildeI18n.translate('mostly unanswered'):'mostly unanswered')+' ('+r.mostlyUnanswered+'%)':null].filter(Boolean).join(' · '))+'</span>'}
// Copy link follows the newest snapshot; Copy this version pins the one shown (audit 30 Nov)
function headingActions(){return '<div class="actions">'+(s.section==='Backgammon'?'<button class="outline" data-dec-open="">'+ic('board')+' '+safe(L('Every decision'))+'</button>':'')+'<button class="outline" data-act="share">'+ic('link')+' Copy link</button><button class="outline" data-act="version">'+ic('copy')+' Copy this version</button>'+(s.ids.length?'<button class="primary" data-goto="compare">'+ic('compare')+' Selected ('+s.ids.length+')</button>':'')+'</div>'}
function versionURL(){const p=new URLSearchParams(serialize());p.set('snapshot',s.snapshot);return location.origin+location.pathname+'?'+p}
// long experiment menus in groups (audit 30 Nov: Languages had 42 entries, Science 57); every track stays its own option
const trackGroups={
 'Reading & Grammar':[['Vision & page input',/^Page input/],['Repeat runs',/^(Page repeat|Repeat runs)/],['English',/^English|· English$/],['French',/^French/],['German',/^German/],['Turkish',/^Turkish|· Turkish$/],['Other',/./]],
 'Logic & Math':[['Vision',/^Vision ·/],['Logic and Math',/^Logic and Math$/],['Logic',/^Logic$/],['Math',/^Math$/],['Other',/./]],
 Science:[["Humanity's First Exam",/^Humanity's First Exam/],['Maths',/^(Earlier set: )?(maths|advanced maths)/i],['Physics',/^(Earlier set: )?physics/i],['Chemistry',/^Chemistry/],['Biology',/^Biology/],['Geometry',/^Geometry/],['Logic',/^Logic/],['Other',/./]]};
const groupOrder={'Reading & Grammar':['English','French','German','Turkish','Vision & page input','Repeat runs','Other'],'Logic & Math':['Logic','Math','Logic and Math','Vision','Other'],Science:['Maths','Physics','Chemistry','Biology','Geometry','Logic',"Humanity's First Exam",'Other']};
function trackOptions(list,chosen){
 const tr=m=>s.ui==='tr'?HildeI18n.translate(m):m;
 const option=t=>'<option value="'+safe(t)+'"'+(t===chosen?' selected':'')+'>'+safe(trackLabel(t))+'</option>';
 const rules=trackGroups[s.section];
 if(!rules)return list.map(option).join('');
 const group=t=>rules.find(([,re])=>re.test(t))[0];
 return groupOrder[s.section].map(g=>{const items=list.filter(t=>group(t)===g);return items.length?'<optgroup label="'+safe(tr(g))+'">'+items.map(option).join('')+'</optgroup>':''}).join('');
}
// Every table in one order (Ümit #12794): its main measure first (best first; an error rate lowest first), or, after a
// click on Cost or Latency, the cheapest or fastest first; rows without the value go last, in the main order.
function costValue(r){const rate=r.unitCost||r.setupReference?.unitCost;const v=rate?.value??r.cost;const basis=rate?.basis||r.costBasis||'';return has(v)&&!(v===0&&/subscription/i.test(basis))?v:null}
function latencyValue(r){const v=inPlaces(r)?r.speed[placeOf(r)]:r.latency??r.setupReference?.latency;return has(v)?v:null}
function ordered(rows){
 const main=r=>{const [label,v]=metric(r);return v===null?null:(label==='Error rate'||r.lowMetric?-v:v)};
 const byMain=(a,b)=>{const x=main(a),y=main(b);return x===null&&y===null?0:x===null?1:y===null?-1:y-x};
 const key=s.sort==='full'?r=>-r.full15.right:s.sort==='cost'?costValue:s.sort==='latency'?latencyValue:s.sort==='mileage'?r=>r.mileage?-r.mileage.value:null:null; // Mileage: the most right answers per dollar first
 // Overall Intelligence: decision models, then chat models, never one ranking across them (codex #21239); a group with
 // no scored row in this view goes after one that has some, so scored rows lead (codex #23427)
 const scoredGroups=new Set(rows.filter(r=>r.section==='Overall Intelligence'&&main(r)!==null).map(r=>r.modelType));
 const cohort=r=>r.section==='Overall Intelligence'?(scoredGroups.has(r.modelType)?0:2)+(r.modelType==='decision'?0:1):r.group==='Workhorse'?1:0; // BugBench: sorted within its two groups
 return rows.map((r,i)=>[r,i]).sort(([a,i],[b,j])=>{
  if(cohort(a)!==cohort(b))return cohort(a)-cohort(b);
  // rows the source keeps unranked below the ranked ones (the harder set's original option order; Ümit #29933)
  if(!!a.belowRanked!==!!b.belowRanked&&!(s.sort==='latency'&&a.section==='Overall Intelligence'))return a.belowRanked?1:-1;
  if(s.sort==='mileage'&&a.mileage&&b.mileage&&canWin(a.mileage)!==canWin(b.mileage))return canWin(a.mileage)?-1:1;
  if(key){const x=key(a),y=key(b);if(x!==null||y!==null){if(x===null)return 1;if(y===null)return -1;if(x!==y)return x-y}}
  return byMain(a,b)||i-j}).map(([r])=>r);
}
let liftedPick=''; // set by resultSurface: a menu shown right under the size tabs (Toolbench)
function resultSurface(f){
 if(pendingOnly(f))return pendingPanel();
 if(s.sort==='mileage'&&!f.rows.some(r=>r.mileage))s.sort='';  // an experiment without Mileage opens by its score
 if(s.sort&&(s.sort==='full')!==(s.section==='BugBench'))s.sort='';  // BugBench sorts by its own two columns, and only it has them
 f={...f,rows:ordered(f.rows)};
 const n=f.rows.length, pageSize=s.section==='Overall Intelligence'?20:10;const last=Math.max(1,Math.ceil(n/pageSize));s.page=Math.min(s.page,last);if(f.chosen)s.track=f.chosen;
 const rows=f.rows.slice((s.page-1)*pageSize,s.page*pageSize);
 const one=rows.find(r=>metric(r)[1]!==null)||rows[0];
 const measure=one?metric(one)[0]:'Outcome';
 const popular={'Overall Intelligence':[...v3Tracks,"Overall Intelligence", "V2 · Text parts only", "V1 · All parts", "V1 · Text parts only", "V2 without tools · All parts", "V2 without tools · Text parts only", "Chat models"],'Reading & Grammar':['English Reading','English abstention option','Dated facts · Parallel','Web grounding · English','English','English: spot the broken questions','French','French: spot the broken questions','German','German: spot the broken questions','d1-2B serving engines','Turkish Reading & Grammar','Turkish Reading','Turkish Grammar'], 'Logic & Math':['Logic','Math','Logic and Math'],Graphs:['Main set','Main set, sample of 1,000','Hard set'],Backgammon:['Risk judgement ranking','League 1','League 2','League 3'], Toolbench:['Results','Finance choice A: which tool first','Finance choice B: step by step','Finance choice C: harder step by step','Tool choice (decision models)'], Science:['Maths','Physics','Advanced maths','Chemistry','Biology','Geometry','Logic','Maths: write the number, no options','Physics: write the number, no options','Chemistry: write the number, no options','Biology: write the number, no options','Geometry: write the number, no options','Logic: write the number, no options','Maths: spot the broken questions','Physics: spot the broken questions','Chemistry: spot the broken questions','Biology: spot the broken questions','Geometry: spot the broken questions','Logic: spot the broken questions','Maths (Turkish)','Physics (Turkish)','Advanced maths (Turkish)','Chemistry (Turkish)','Biology (Turkish)','Geometry (Turkish)','Logic (Turkish)','Maths: write the number, no options (Turkish)','Physics: write the number, no options (Turkish)','Chemistry: write the number, no options (Turkish)','Biology: write the number, no options (Turkish)','Geometry: write the number, no options (Turkish)','Logic: write the number, no options (Turkish)','Maths: spot the broken questions (Turkish)','Physics: spot the broken questions (Turkish)','Chemistry: spot the broken questions (Turkish)','Biology: spot the broken questions (Turkish)','Geometry: spot the broken questions (Turkish)','Logic: spot the broken questions (Turkish)']};
 const visibleTracks=(['Learning','Learning pilot','Vision'].includes(s.panel)?f.tracks:popular[s.section]||[]).filter(t=>f.tracks.includes(t));
 // Backgammon as its own page has it (Ümit #11706, #11710): Risk judgement and Learning first, the leagues after;
 // Learning is its own panel, so its tab switches panels and the others come back to Results.
 const bgTabs=s.section==='Backgammon'&&['Results','Learning'].includes(s.panel)&&(data.get(s.snapshot)||[]).some(r=>r.section==='Backgammon'&&r.track.startsWith('Learning ·'));
 // One way to switch experiments, not a menu beside tabs that list the same ones (Ümit #12548, #12549): the section's
 // main experiments as tabs, the rest behind 'More experiments', opened while one of them is shown.
 // Toolbench in two parts (Ümit #18988, toolbench #18993): Finance (our finance tools: Results, Harder set, the
 // finance choice tracks, Tool-call confidence) and General tools (the public Tool choice benchmarks); the part of the
 // shown experiment is chosen, and only that part's experiments are listed
 const tbGeneral=['Tool choice (decision models)','Tool choice consistency'];
 const tbPart=t=>tbGeneral.includes(t)?'general':'finance';
 const inPart=t=>s.section!=='Toolbench'||tbPart(t)===tbPart(f.chosen);
 const main=(bgTabs?popular.Backgammon.filter(t=>f.tracks.includes(t)):visibleTracks).filter(inPart);
 const extra=f.tracks.filter(t=>!main.includes(t)&&!(bgTabs&&t.startsWith('Learning ·'))&&inPart(t));
 const tbFirst=part=>[...(popular.Toolbench||[]),...f.tracks].find(t=>f.tracks.includes(t)&&tbPart(t)===part);
 // the inner part is 'Finance tools', apart from the Finance thesis bench (audit 30 Nov); its tracks keep their names
 const partLine=s.section==='Toolbench'&&tbFirst('general')&&tbFirst('finance')?'<div class="trackTabs inline" role="group" aria-label="Tool calling part">'+[['finance','Finance tools'],['general','General tools']].map(([p,label])=>'<button data-track="'+safe(tbFirst(p))+'" aria-pressed="'+(tbPart(f.chosen)===p)+'">'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)(label))+'</button>').join('')+'</div>':'';
 const tabFor=t=>bgTabs?'<button data-bg-track="'+safe(t)+'" aria-pressed="'+(s.panel==='Results'&&t===f.chosen)+'">'+safe(trackLabel(t))+'</button>'
  :'<button data-track="'+safe(t)+'" aria-pressed="'+(t===f.chosen)+'">'+safe(trackLabel(t))+'</button>';
 const more=extra.length?'<details class="moreTracks"'+(extra.includes(f.chosen)&&s.panel==='Results'||!bgTabs&&extra.includes(f.chosen)?' open':'')+'><summary>'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('More experiments'))+' <span class="count">'+extra.length+'</span></summary><div class="trackTabs" role="group" aria-label="More experiments">'+extra.map(tabFor).join('')+'</div></details>':'';
 // Many experiments (Science's English and Turkish sets, its subjects) are one dropdown, not a wall of tabs (Ümit #16227)
 // Backgammon's own tabs stay tabs, on the Table row, and its other experiments are one menu (Model Atlas plan #15323)
 const bgPick=bgTabs?'<div class="trackTabs inline" role="group" aria-label="Experiment tabs">'+main.flatMap((t,i)=>i===0?[tabFor(t),'<button data-panel="Learning" aria-pressed="'+(s.panel==='Learning')+'">'+safe(trackLabel('Learning'))+'</button>']:[tabFor(t)]).join('')+'</div>'+(extra.length?'<div class="trackPick"><select data-filter="track" aria-label="More experiments"><option value=""'+(extra.includes(f.chosen)?'':' selected')+' disabled>'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('More experiments'))+' ('+extra.length+')</option>'+extra.map(t=>'<option value="'+safe(t)+'"'+(t===f.chosen?' selected':'')+'>'+safe(trackLabel(t))+'</option>').join('')+'</select></div>':''):'';
 // every bench but Backgammon (its own tabs, above) uses Toolbench's menu, even for a few experiments: tabs ran off a
 // phone's screen (Ümit #19829, #19853)
 const menuSections=sections.filter(x=>x!=='Backgammon');
 const pickMenu=bgPick||(!bgTabs&&(main.length+extra.length>4||menuSections.includes(s.section)&&main.length+extra.length>1)?partLine+'<div class="trackPick"><label><span>'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('Experiment'))+'</span> <select data-filter="track" aria-label="Experiment">'+trackOptions([...main,...extra],f.chosen)+'</select></label></div>':'');
 // the experiment menu directly under the size tabs, not in the table's corner (Ümit #19193)
 liftedPick=menuSections.includes(s.section)&&!bgPick&&pickMenu?'<div class="liftedPick">'+pickMenu+'</div>':'';
 const pick=liftedPick?'':pickMenu;
 const trackTabs=liftedPick?'':pick||(main.length+extra.length>1||partLine?partLine+'<div class="trackTabs" role="group" aria-label="Experiment tabs">'+main.flatMap((t,i)=>bgTabs&&i===0?[tabFor(t),'<button data-panel="Learning" aria-pressed="'+(s.panel==='Learning')+'">'+safe(trackLabel('Learning'))+'</button>']:[tabFor(t)]).join('')+'</div>'+more:'');
 const dims=key=>uniq(f.rows.map(r=>r[key]).filter(v=>v!==undefined));
 const labels=[s.section,...['lang','mode'].map(k=>dims(k).length===1?dims(k)[0]:null),dims('n').length===1&&dims('unit').length===1&&f.rows.every(r=>has(r.n)||textOnlyGraph(r))?fmtNum(dims('n')[0])+' '+dims('unit')[0]:null].filter(Boolean);
 const radio=(layout,label,icon)=>'<button aria-pressed="'+(s.layout===layout)+'" class="'+(s.layout===layout?'active':'')+'" data-layout="'+layout+'">'+ic(icon)+label+'</button>';
 let content='';
 const roster=s.section==='Toolbench'&&rows.some(r=>r.track==='Candidate setups'); // the pre-run roster's own table
 if(!n)content='<div class="empty"><strong>No records match these filters.</strong>Choose another source snapshot or reset your filters.<br><button class="textLink" data-act="reset">Reset filters</button></div>';
 else if(s.section==='BugBench')content=bugTable(rows);
 else if(s.layout==='resources')content=usageTable(rows);
 else if(s.layout==='chart'&&!roster){
  const primary=metric(one);
  const signed=primary[2]===' pp';
  const scale=signed?Math.max(1,...f.rows.map(r=>Math.abs(metric(r)[1]||0))):primary[2]===' PR'?Math.max(1,...f.rows.map(r=>Number(r.err)||0)):100;
  content='<p class="smallnote chartHint">'+safe(measure)+' · '+(primary[2]===' PR'?'lower is better':'published scale')+'</p>'+rows.map(r=>{
   if(textOnlyGraph(r))return '<div class="chartRow"><div>'+recButton(r)+'</div></div>';
   const [label,v,u]=metric(r);const width=v===null||label!==measure?0:Math.min(signed?50:100,Math.abs(v)/scale*(signed?50:100));const pos=signed?(v<0?'right:50%;':'left:50%;'):'';return '<div class="chartRow"><div>'+recButton(r)+'</div><div class="miniBar '+(signed?'signedBar':'')+(r.section==='Overall Intelligence'?' wideBar':'')+'"><span style="'+pos+barColor(r)+'width:'+width+'%"></span></div><span class="value">'+(v===null?nil:val(v,1)+safe(u===' pp'?' points':u)+marginTag(r))+'</span>'+checkbox(r)+'</div>'}).join('')
 }else{
  const md=s.layout==='metrics';
  const candidates=roster;
  const besideLabel=rows.find(r=>r.besideLabel)?.besideLabel;
  // Hallucination beside the score, never in it, like Artificial Analysis (Ümit #19232/#19235, toolbench #19255)
  const hallCol=!md&&!candidates&&rows.some(r=>has(r.hall));
  // a 'Norm. score' that only repeats the share right (Toolbench's Harder set: 66% beside 66) is left out (toolbench #19437)
  const sameNorm=(measure==='Raw accuracy'&&!besideLabel&&s.panel!=='Learning'&&rows.every(r=>!has(r.norm)||!has(r.acc)||Math.abs(r.norm-r.acc*100)<0.05))||(s.panel!=='Learning'&&rows.some(r=>r.indexLabel)&&rows.every(r=>r.indexLabel||!has(r.norm)));
  // the permanent column is the source's rank, ties and all; the active sort is named apart, in the strip above (audit 30 Nov)
  // the index views carry tie letters, which say what a shared rank would, so they have no rank column (Ümit #30379 item 4)
  const noRank=s.section==='Overall Intelligence';
  const hideUsage=hasV2Index() && s.section==='Overall Intelligence' && [...v3Tracks,'Overall Intelligence','V2 · Text parts only','V1 · All parts','V1 · Text parts only','Right answers only, eight parts','V2 without tools · All parts','V2 without tools · Text parts only'].includes(f.chosen) && !md;
  const showPass=hideUsage&&f.chosen==='Overall Intelligence'&&rows.some(r=>r.v2Pass);
  const openList=v3Edition(f.chosen)?.open,showMileage=!md&&v3Tracks.includes(f.chosen)&&rows.some(r=>r.mileage),bestMileage=Math.max(...f.rows.map(r=>r.mileage&&canWin(r.mileage)?r.mileage.value:0));
  const heads=candidates?['Candidate and setup','Run status','Cost','Latency','Model type','Size verification']:md?['Model and setup','Cost','Latency','ECE','Invalid','Abstained']:[...(noRank?[]:['Published rank¹']),'Model and setup',measure,...(sameNorm?[]:[s.panel==='Learning'?'Verdict':measure==='Normalized score'?'Raw accuracy':besideLabel||'Norm. score']),...(hallCol?['Hallucination']:[]),...(showMileage?['Mileage']:[]),...(showPass?['Cost of one pass']:hideUsage?[]:['Cost','Latency'])];
  const sortKey={Cost:'cost',Latency:'latency',Mileage:'mileage'};
  // a missing value: Not run, Not reported (another row of this experiment has the field) or Not applicable (none has)
  // scores show one decimal, rounded once from the exact value (Ümit #30616, in place of #30309's whole numbers); the
  // interval is in the record. A tie-group letter goes beside the main score only (76.6 A).
  const dec1=v=>fmtNum(v,1,true);
  const cell=(r,v,key)=>has(v)?'<span class="value">'+safe(key==='acc'||key==='norm'?dec1(v):fmtNum(v,1,true))+'</span>':missing(r,f.rows.some(x=>has(x[key])));
  // letters compare the 13 index decision models only, so they show on a table of decision models (on a mixed tab: its
  // decision-model filter); every other row keeps its rank or rank range (Ümit #30347/#30352)
  const showTie=openList||f.rows.every(r=>r.modelType==='decision');
  const tieTag=r=>showTie&&r.tieGroup?' <span class="tieGroup" title="'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('Models that share a letter are not separated by a test on the same questions'))+'">'+safe(r.tieGroup)+'</span>':'';
  // a place among the rows shown (a filter or the 13-model default ranks within what it shows; Ümit #30463 item 1), and a
  // place several rows share as the range they hold ("2–6", Ümit #30309)
  const ranked=f.rows.filter(x=>Number.isInteger(x.rank));
  const rankText=r=>{if(!Number.isInteger(r.rank))return String(r.rank);const at=1+ranked.filter(x=>x.rank<r.rank).length,n=ranked.filter(x=>x.rank===r.rank).length;return n>1?at+'\u2013'+(at+n-1):String(at)};
  const v31=openList||v3Edition(f.chosen)?.name==='V3.1'; // its score column is called Score (Ümit #45648)
  // the "?" beside the score and Mileage (Ümit #45638)
  const tests=v3Tracks.includes(f.chosen)&&/(\d+) (?:parts|tests)$/.exec(measure)?.[1];
  const helpMark=k=>{const text=k==='mileage'?'How much intelligence a model gives you for one dollar, at its maker\'s list price. We count right answers. Higher is better. Only models that get more answers right than wrong can win Mileage.':k===''&&tests?`The average of ${tests} tests, from 0 to 100. Every test counts the same. If two models share a letter, the gap is within the margin of error.`:'';
   return text?'<button type="button" class="tipBtn" aria-label="'+(k?'What Mileage means':'What the score means')+'" aria-expanded="false" data-tip="'+safe(text)+'">?</button>':''};
  const head=h=>{const k=sortKey[h]??(h===measure?'':null);const tip=HEAD_HELP[h]?' title="'+safe(HEAD_HELP[h])+'"':'';const cls=['Model and setup','Candidate and setup'].includes(h)?' class="modelCol"':h==='Published rank¹'?' class="rankCol"':'';if(k===null||candidates)return '<th scope="col"'+cls+tip+'>'+safe(h)+'</th>';
   const on=s.sort===k,up=k&&k!=='mileage';return '<th scope="col"'+cls+tip+' aria-sort="'+(on?(up?'ascending':'descending'):'none')+'"><button class="sortHead'+(on?' on':'')+'" data-sort="'+k+'">'+(k==='mileage'?'<span lang="en">Mileage</span>':safe(k===''&&v31?'Score':h))+(on?'<span aria-hidden="true"> '+(up?'↑':'↓')+'</span>':'')+'</button>'+helpMark(k)+(k==='mileage'?'<span class="headNote">right answers per dollar</span>':'')+'</th>'};
  // a table where the 13-model test separates no pair: one line instead of a column of identical letters (Ümit #30359)
  // where letters show, one line says what they compare (Ümit #30379)
  const note=m=>'<p class="sourceNote">'+safe(s.ui==='tr'?HildeI18n.translate(m):m)+'</p>';
  const oiV3=v3Tracks.includes(f.chosen);
  const oiV2=hasV2Index()&&s.section==='Overall Intelligence'&&["Overall Intelligence", "V2 · Text parts only", "V1 · All parts", "V1 · Text parts only", "V2 without tools · All parts", "V2 without tools · Text parts only", "Right answers only, eight parts"].includes(f.chosen);
  const v2PartNote=v2Snapshots.has(s.snapshot)?' The v2 part letters across '+v2Rows().length+' models are on the Overall Intelligence page.':'';
  content=(openList?'<div class="toggleGroup openViews" role="group" aria-label="Experiment">'+v3Edition(f.chosen).tracks.map(t=>'<button data-track="'+safe(t)+'" aria-pressed="'+(t===f.chosen)+'" class="'+(t===f.chosen?'active':'')+'">'+safe(t.split(' · ')[1])+'</button>').join('')+'</div>':'')+(f.rows.some(r=>r.tiesNone)?note('No two of the 15 v1 index models are separated on these questions.'+v2PartNote):'')
   // the v2 index views keep one short line under the table; the letters and cost notes are in Method (Ümit #32843)
   +(showTie&&!oiV2&&!oiV3&&f.rows.some(r=>r.tieGroup)?note('Letters here compare the 15 v1 index models.'+v2PartNote):'')
   +(oiV3?v3PartTables(f.chosen):showPass?partTables():'')
   +(oiV3&&!md?'<h3 class="listTitle">'+(s.sort==='mileage'?'<span>Mileage</span> <small>right answers per dollar · higher is better</small>':'<span>Overall Intelligence score</span>')+'</h3>':'')+'<div class="tableScroll"><table'+(hideUsage?' class="indexScores"':'')+'><thead class="tableHead"><tr><th class="checkCol"><span class="sr">Select</span></th>'+heads.map(head).join('')+'<th><span class="sr">Details</span></th></tr></thead><tbody>'+rows.map(r=>{
    const [label,m,u]=metric(r);
    if(candidates)return '<tr><td class="checkCol">'+checkbox(r)+'</td><td class="modelCol">'+recButton(r)+'</td><td>'+statusTag(r)+'</td>'+usageColumns(r)+'<td>'+safe(typeTitles[r.modelType]||'Unclassified')+'</td><td>'+safe(sizeTitles[r.modelClass]||'Unverified')+'</td><td><button class="rowDetails" data-detail="'+r.id+'" aria-label="'+safe(r.name)+' details">'+ic('right')+'</button></td></tr>';
    let main='<td class="checkCol">'+checkbox(r)+'</td>';
    if(!md&&!noRank)main+=textOnlyGraph(r)?'<td class="rankCol"></td>':'<td class="rankCol" title="Published rank or statistical tier">'+(has(r.rank)?safe(rankText(r)):missing(r,true,true))+'</td>';
    // no status or coverage text ('3/5 · missing …') inside the table: tap the model for it (Ümit #23451)
    // under a name: a link to the view that explains it, or, with no view to open, a plain note (Ümit #30379 item 4)
    main+='<td class="modelCol">'+recButton(r)+(r.trackLink?(r.trackLink.track?'<button class="textLink sub" data-track-link="'+safe(r.trackLink.track)+'">'+safe(s.ui==='tr'?HildeI18n.translate(r.trackLink.label):r.trackLink.label)+'</button>':'<span class="sub">'+safe(s.ui==='tr'?HildeI18n.translate(r.trackLink.label):r.trackLink.label)+'</span>'):'')+'</td>';
    // beside a headline score: the share right, with the calibration error under it (Ümit #19137)
    const second=measure==='Normalized score'?cell(r,has(r.acc)?r.acc*100:null,'acc'):besideLabel&&r.besideLabel?'<span class="value">'+safe(has(r.norm)?dec1(r.norm):'')+'</span>'+(has(r.ece)?'<span class="sub">'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('calibration error'))+' '+safe(fmtNum(r.ece*100,1))+'%</span>':''):cell(r,r.norm,'norm');
    if(textOnlyGraph(r))main+='<td colspan="'+(heads.length-(md?1:2))+'"></td>';
    else if(md)main+=usageColumns(r)+'<td>'+cell(r,has(r.ece)?r.ece*100:null,'ece')+'<span class="sub">'+(has(r.ece)?'points':'')+'</span></td><td>'+cell(r,r.invalid,'invalid')+'</td><td>'+cell(r,r.abst,'abst')+'</td>';
    else main+='<td><div class="measure"><span class="value">'+(m===null?missing(r):safe((u==='%'||u==='/100')&&!r.lowMetric?dec1(m):fmtNum(m,r.lowMetric?.digits??1,true))+(u==='%'?'%':u===' pp'?' points':'')+tieTag(r)+marginTag(r))+'</span>'+(m!==null&&u!==' PR'&&u!==' pp'&&!r.lowMetric?'<div class="miniBar'+(r.section==='Overall Intelligence'?' wideBar':'')+'"><span style="'+barColor(r)+'width:'+Math.max(0,Math.min(100,m))+'%"></span></div>':'')+'</div>'+(label!==measure&&m!==null?'<span class="sub">'+safe(label)+'</span>':'')+'</td>'+(sameNorm?'':'<td>'+(s.panel==='Learning'?(r.verdict?safe(r.verdict):missing(r)):second)+'</td>')+(hallCol?'<td'+(r.hallLabel?' title="'+safe(r.hallLabel)+'"':'')+'><span class="value">'+(has(r.hall)?val(r.hall,1)+'%':missing(r))+'</span></td>':'')+(showMileage?'<td class="passCost miles'+(r.mileage&&!canWin(r.mileage)?' noWin':'')+'">'+(r.mileage?'<div class="measure"><span class="value">'+milesText(r.mileage)+'</span>'+(canWin(r.mileage)?'<div class="miniBar wideBar"><span style="'+barColor(r)+'width:'+(100*r.mileage.value/bestMileage).toFixed(2)+'%"></span></div>':'')+'</div>':'—')+'</td>':'')+(showPass?'<td class="passCost">'+(r.v2Pass?'$'+r.v2Pass.usd.toFixed(2)+(r.v2Pass.gpu?' †':r.v2Pass.missing?' *':''):'—')+'</td>':hideUsage?'':usageColumns(r));
    return '<tr class="'+(s.ids.includes(r.id)?'selectedRow':'')+'">'+main+'<td><button class="rowDetails" data-detail="'+r.id+'" aria-label="'+safe(r.name)+' details">'+ic('right')+'</button></td></tr>'
  }).join('')+'</tbody></table></div>'
   +(oiV3?note('A shared letter means the test did not separate the two models in this view. Compare letters within one table only.')+(openList?v3Edition(f.chosen).under[+(f.chosen!==v3Edition(f.chosen).tracks[0])].map(note).join(''):showMileage?note('Mileage: right answers per dollar at the maker’s list price, and below it the wrong ones. Higher is better; the longest bar is the winner. A number in grey can’t win, because the model doesn’t get more answers right than wrong. Mileage has no weight and never changes a score.'):'')+(v3Edition(f.chosen)?.name==='V3.1'?note(f.chosen==='V3.1 · Text parts only'?'In Maths, Code tracing, Shuffle and Science, the answer options sometimes give the right answer away. Without the questions that can be guessed from the options alone, GLiDE v1.3 and Gemini Decision 2 still share first place, but the order within these tests can change.':'In Maths, Code tracing, Shuffle, Science and Charts, the answer options sometimes give the right answer away. Without the questions that can be guessed from the options alone, Gemini Decision 2 still comes first overall, but the order within these tests can change.'):'')+(f.rows.some(r=>r.noPlace)?note('Solon 1.0 reads text only, so it has no place in this list. It is ranked on the text parts.'):''):'')
   +(showTie&&oiV2&&f.rows.some(r=>r.tieGroup)?note('Two models that share a letter are within each other’s margin of error, in a test on the same questions.'+(showPass?' * and † are explained in Method.':'')):'')
 }
 const heading=s.section==='BugBench'?'BugBench':v3Edition(f.chosen)?.open?"Open models from 8B to 15B":s.section==='Toolbench'?(roster?'Candidate setups':'Results'):s.panel==='Learning'?'Learning results':s.panel==='Learning pilot'?'Learning pilot results':'Experiment results';
 const lower=one&&(measure==='Error rate'||one.lowMetric);
 // Overall Intelligence where no shown row has every part (e.g. the Tiny filter's decision models): say so above the
 // table instead of 'highest first' over rows without a score (codex #23427)
 const noneScored=s.section==='Overall Intelligence'&&n&&!f.rows.some(r=>metric(r)[1]!==null);
 const sortNote=noneScored?'<span class="sortNote"><span>'+safe((m=>s.ui==='tr'?HildeI18n.translate(m):m)('No row here has every part yet, so none has a score; each shows which parts it has.'))+'</span></span>'
  :n&&!roster?'<span class="sortNote"><span>Sorted by</span>: <strong>'+safe(s.sort==='cost'?'Cost':s.sort==='latency'?'Latency':s.sort==='mileage'?'Mileage':s.sort==='full'?BUG15:measure)+'</strong> · <span>'+(s.sort==='cost'?'lowest first':s.sort==='latency'?'fastest first':lower?'lowest first':'highest first')+'</span></span>':'';
 return '<div class="topline"><h2 id="resultsHeading" tabindex="-1">'+heading+' <span class="count">'+fmtNum(n,0)+'</span></h2>'+headingActions()+'</div><div class="panel">'+(s.section==='BugBench'?'':'<div class="panelTools"><div class="toggleGroup">'+radio('table','Table','table')+radio('resources','Cost & latency','clock')+(s.section==='Toolbench'?'':radio('chart','Chart','chart')+radio('metrics','Metrics','filters'))+'</div>'+(pick||'')+'</div>')+(pick?'':trackTabs)+'<div class="contextStrip"><span class="dot"></span>'+(s.section==='BugBench'||v3Edition(f.chosen)?.open?[labels[0],'2027 V1',...labels.slice(1)]:labels).map(safe).join('<span class="divider">/</span>')+sortNote+'</div>'+content+(n?'<div class="pager"><span>'+((s.page-1)*pageSize+1)+'–'+Math.min(s.page*pageSize,n)+' / '+fmtNum(n,0)+' records</span><div class="actions"><button class="square" data-page="-1" aria-label="Previous page" '+(s.page===1?'disabled':'')+'>'+ic('left')+'</button><span>'+s.page+' / '+last+'</span><button class="square" data-page="1" aria-label="Next page" '+(s.page===last?'disabled':'')+'>'+ic('right')+'</button></div></div>':'')+'</div><p class="smallnote">'+(roster?'Select a candidate to inspect its eligibility and source.':s.section==='BugBench'?'Select a model to inspect its method and units.':'¹ Published rank or statistical tier, as the source gives it, ties included; it does not follow the sort. A dash means the source reports no value. Select a model to inspect its method and units.')+'</p>'
}
function selected(){return s.ids.map(id=>records.get(id)).filter(Boolean)}
// an incomplete index row's coverage ('3/5 · missing …') in its details and on Compare cards, never in a results table
// (codex #21239; Ümit #23451)
function statusTag(r){return '<span class="pill '+(r.status==='Published'?'':'mutedPill')+'">'+safe(r.coverageNote||r.status)+'</span>'}
function metricEntries(r){
 const p=v=>has(v)?fmtNum(v*100,1,true)+'%':null;  // the record keeps one decimal (Ümit #30309)
 const entry=(label,value,hint)=>({label,value,hint});
 const m=usage(r);
 const hint=(...items)=>items.filter(Boolean).join(' · ');
 return [
 entry(r.full15?r.passLabel:'Raw accuracy',p(r.acc),has(r.right)&&has(r.n)?fmtNum(r.right,2)+' / '+fmtNum(r.n,0):null),...(r.full15?[entry(BUG15,p(r.full15.right/r.n),r.full15.right+' / '+r.n),...[['5 min','five'],['15 min','full']].map(([l,k])=>entry('Mileage · '+l,perDollar(r.miles[k].fixed)+'/$',dollars(r.miles[k].usd)+' · All 207 attempts at list price'))]:[]),
 ...(v3Edition(r.file)?.open?[]:[entry(v3Edition(r.file)?.previous,has(r.v3Previous)?fmtNum(r.v3Previous,1,true):null)]),entry(r.indexLabel||r.besideLabel||'Normalized score',has(r.norm)?fmtNum(r.norm,1,true):null,r.normLabel||'0 = chance, 100 = every answer right; below chance is negative'),
 entry(r.rankType||'Published rank',r.rank),entry('Confidence interval',ciValue(r),r.ciType),
 ...(r.mileage?[entry('Mileage',fmtNum(r.mileage.value,0)+' right answers/$',`${fmtNum(r.mileage.right,0)} right and ${fmtNum(r.mileage.of-r.mileage.right,0)} wrong answers in the full run, which costs $${r.mileage.usd.toFixed(3)} at the maker’s list price ($${r.mileage.price} per million input tokens). ${canWin(r.mileage)?'':'The model doesn’t get more answers right than wrong, so it can’t win Mileage. '}It has no weight in the score.`)]:[]),
 ...(r.full15?r.tieGroup?[entry('Tie group · 5 min',r.tieGroup,BUG_LETTERS),entry('Tie group · 15 min',r.full15.letters,BUG_LETTERS)]:[]:[entry('Tie group',r.tieGroup||null,'models that share a letter are not separated by a test on the same questions')]),
 entry('Cost',m.cost.value,hint(m.cost.scope,m.cost.unit,m.cost.basis)),
 entry('Latency',m.time.value,hint(m.time.scope,m.time.basis)),
 ...(inPlaces(r)?[entry('Latency by place',allPlaces(r),'Typical time over 300 answers from each place')]:r.speed?[entry('Latency by place',`Iowa ${millis(r.speed.iowa)} · Virginia ${millis(r.speed.virginia)} · Zurich ${millis(r.speed.zurich)}`,'One run from Iowa, two from Virginia, one from Zurich')]:[]),
 ...(r.unitCost&&has(r.cost)?[entry('Full run cost',money(r.cost,r.costUpper),hint(r.costUnit,r.costBasis))]:[]),
 ...(r.totalRequestTime?[entry('Summed request time',duration(r.totalRequestTime.seconds),r.totalRequestTime.scope)]:[]),
 ...(has(r.timingP90)?[entry('P90 request latency',(r.speed?millis:duration)(r.timingP90),'Per request')]:[]),
 entry('Calibration · ECE',has(r.ece)?fmtNum(r.ece*100,2)+' points':null),
 ...(has(r.hall)?[entry('Hallucination',fmtNum(r.hall,1)+'%',r.hallLabel)]:[]),
 entry('Confidence',p(r.confidence),[r.confType,r.confSource].filter(Boolean).join(' · ')),
 entry('Invalid responses',r.invalid,'responses'),entry('Abstentions',r.abst,'responses'),entry('Risk judgement',has(r.risk)?fmtNum(r.risk,2)+' / 100':null,has(r.riskN)?fmtNum(r.riskN)+' decisions with a risk or safety tradeoff':null),
 entry('Error rate',has(r.err)?fmtNum(r.err,3)+' PR':null),...(r.lowMetric?[entry(r.lowMetric.label,has(r.lowMetric.value)?fmtNum(r.lowMetric.value,r.lowMetric.digits??2)+(r.lowMetric.unit||''):null,'lower is better')]:[]),entry('Risk interval',r.riskCI?.map(x=>fmtNum(x,2)).join(' – ')),
 entry(r.section==='Backgammon'?'Brier':'Chosen-answer Brier',has(r.brier)?fmtNum(r.brier,4):null),entry('AUROC',has(r.auroc)?fmtNum(r.auroc,4):null),
 entry('Decision Score',has(r.decisionScore)?fmtNum(r.decisionScore,2):null),entry('Exact match',p(r.exact)),...Object.entries(r.extraMetrics||{}).map(([k,v])=>{const labels={wrong_answer_recall:'Wrong answer recall',false_alarm_rate:'False alarm rate',gpu_seconds_per_1000:'GPU seconds / 1,000 requests',latency_s_p90:'P90 latency (s)',non_hallucination:'Non-hallucination (abstained of answers not right)',seed_min:'Lowest run accuracy',seed_max:'Highest run accuracy',run_cost_usd:'Modeled GPU cost of the whole run (not an invoice)'};if(v3Edition(r.file))return entry(testName(k),fmtNum(v,1,true));return entry(labels[k]||k,typeof v==='string'?v:k==='run_cost_usd'?'$'+fmtNum(v,4)+' USD':k.endsWith('recall')||k.endsWith('rate')||['non_hallucination','seed_min','seed_max'].includes(k)?p(v):fmtNum(v,3))}),...Object.entries(r.learningMetrics||{}).map(([label,v])=>entry(LEARN_LABELS[label]?.[0]??label,typeof v==='number'?fmtNum(v,3):v,LEARN_LABELS[label]?.[1])),entry('Published improvement verdict',r.verdict),entry('Confidence ≥ 0.99',r.sure?fmtNum(r.sure.answers)+' answers · '+fmtNum(r.sure.wrong)+' incorrect':null)
 ]}
// the three destinations of a record (audit 30 Nov): its bench's page, the source file at the snapshot's commit, and that
// commit's whole tree
function sourceLinks(r){if(r.section==='BugBench')return '<div class="sourceLinks">'+ext(new URL(r.file,location.href).href,'Results and paired tests')+'</div>';const edition=v3Edition(r.file);if(edition)return '<div class="sourceLinks">'+ext(new URL(edition.file,location.href).href,(edition.open?"Scores and paired tests":edition.name+' scores and paired tests'))+(edition.name==='V3.1'?ext(new URL('overall-intelligence/mileage-v3.1.json',location.href).href,'Mileage: prices, tokens and costs')+ext(new URL('overall-intelligence/speed-v3.1.json',location.href).href,'Latency: all four runs')+ext(new URL('overall-intelligence/drex-v3.1.json',location.href).href,'Drex Max v2.5 and v2: all results'):'')+'</div>';if(r.file==='overall-intelligence/english-reading-gd2.json')return '<div class="sourceLinks">'+ext(new URL(r.file,location.href).href,'English Reading run summary')+'</div>';if(r.file==='overall-intelligence/index-v2.json')return '<div class=sourceLinks>'+ext(sourcePage(r),'Method')+ext(fileURL(r),'Scores and paired tests')+'</div>';return '<div class="sourceLinks">'+ext(sourcePage(r),'Benchmark page')+ext(fileURL(r),'Source data')+ext(revisionURL(snap(r)),'Exact revision')+(r.additionalSource?ext(fileURL(r,r.additionalSource),'Metric source'):'')+(r.normSource&&has(r.norm)?ext(fileURL(r,r.normSource),'Score source'):'')+(r.rankSource?ext(fileURL(r,r.rankSource),'Source table'):'')+uniq([...(r.performanceSources||[]),r.unitCost?.file,r.setupReference?.unitCost?.file,r.setupReference?.file].filter(f=>f&&![r.file,r.rankSource,r.additionalSource].includes(f))).map(f=>ext(fileURL(r,f),'Cost and timing source')).join('')+'</div>'}
function detailsDl(r){
 // a text-only Graphs notice has no run: only who it is, why there is no chart score, and which record this is (Ümit #33702)
 if(textOnlyGraph(r))return '<dl class="detailDl">'+[['Model type',typeTitles[r.modelType]||'Unclassified'],['Model class',sizeTitles[r.modelClass]||'Unclassified'],['Method',r.method],['Snapshot and record',[dateLabel(snap(r)),r.ref].filter(Boolean).join(' · ')]].map(([k,v])=>'<dt>'+safe(k)+'</dt><dd>'+safe(v)+'</dd>').join('')+'</dl>';
 // a field this experiment reports for another setup is Not reported here; one no setup of it reports is Not applicable;
 // a setup that was not run has neither (audit 30 Nov: a reading record listed risk judgement as unknown)
 const peers=(data.get(snap(r))||[]).filter(x=>x.section===r.section&&x.track===r.track&&x.id!==r.id);
 const reported=new Set(peers.flatMap(x=>metricEntries(x).filter(e=>has(e.value)).map(e=>e.label)));
 const empty=metricEntries(r).filter(e=>!has(e.value)).map(e=>e.label);
 const absent=empty.filter(l=>reported.has(l)),outside=empty.filter(l=>!reported.has(l));
 const [,m,u]=metric(r);
 const fields=[
 ['Model type',typeTitles[r.modelType]||'Unclassified'],['Model class',sizeTitles[r.modelClass]||'Unclassified'], ['Method',r.method||'The source does not specify a method for this record.'],['Sample',has(r.n)?fmtNum(r.n)+' '+r.unit:r.components?'Reading, Logic & Math and Backgammon use separate samples.':'Not specified by the source.'],
 [r.when||'Experiment date',r.date||'Not specified by the source.'],['Run status',r.status+(r.why?' · '+r.why:'')],
 ['Verified findings',r.status!=='Published'?'This status has no confirmed finding.':r.verdict?'Published improvement verdict: '+r.verdict+'.':m!==null?(s.ui==='tr'?HildeI18n.translate(metric(r)[0]):metric(r)[0])+' '+fmtNum(m,3)+u+'. Observation reported by the source.':'No numeric outcome is published for this record.'],
 r.status==='Not run'?['Not run',absent.length?absent.join(', '):'This setup was not run.']:['Not reported',absent.length?absent.join(', '):'Every measure of this experiment has a value.'],
 ...(outside.length?[['Not applicable',outside.join(', ')]]:[]),['Tentative findings and source notes',r.status==='Provisional'?'The source marks this result as provisional.':r.tent||'The source does not flag a tentative finding.'],
 ['Method limitations',r.limit||'The source gives no additional method limitation for this record.'],
 ['Snapshot and record',[dateLabel(snap(r)),r.version,r.ref].filter(Boolean).join(' · ')]
 ];
 if(r.seeds)fields.push(['Repeat records',r.seeds.map(v=>'Seed '+v.seed+' · '+v.right+' / '+v.n+' · '+v.run_id).join(' | ')]);
 if(r.components)fields.push(['Published components',Object.entries(r.components).map(([key,v])=>key+' '+(v?fmtNum(v[0],2)+' / 100 · n='+fmtNum(v[1]):'no record')).join(' | ')]);
 return '<dl class="detailDl">'+fields.map(([k,v])=>'<dt>'+safe(k)+'</dt><dd>'+safe(v)+'</dd>').join('')+'</dl>'
}
function metricGrid(r,full){const entries=metricEntries(r);return '<div class="metricGrid">'+entries.filter(e=>full||has(e.value)||['Cost','Latency'].includes(e.label)).map(e=>'<div class="metricBlock"><div class="metricLabel">'+safe(e.label)+'</div><div class="metricData">'+(has(e.value)?safe(e.value):textOnlyGraph(r)?'<span class="nil" aria-label="No chart run">—</span>':['Cost','Latency'].includes(e.label)?safe(unavailable(r)):nil)+(e.hint&&has(e.value)?'<span class="sub">'+safe(e.hint)+'</span>':'')+'</div></div>').join('')+'</div>'}
// an older snapshot where two settings shared one record id (Zeki #30372/#30390) cannot say which earlier row is this
// one's, so its rows sit out of History; their own links still open them
function earlier(r){return [...records.values()].filter(x=>x.match===r.match&&x.id!==r.id&&!x.sharedId&&!r.sharedId).sort((a,b)=>a.id.localeCompare(b.id))}
// Record history on demand (audit 30 Nov: opening one record fetched every snapshot, about 16 MB each): the record shows at
// once; History, when opened, loads the snapshot before the record's, and any other only when the reader picks it.
// 'Loading history', 'No earlier record' and 'Could not load history' are distinct states.
const historyState=new Map(), historyPicked=new Map(); // record id -> 'loading' | 'error'; record id -> snapshot the reader picked
function historyBox(r,open){return '<details class="historyBox" data-history-of="'+safe(r.id)+'"'+(open?' open':'')+'><summary>History</summary><div class="historyBody">'+(open?historyBody(r):'')+'</div></details>'}
function historyBody(r){
 const at=dates.indexOf(snap(r)),older=dates.slice(at+1),checked=older.filter(v=>data.has(v)),state=historyState.get(r.id);
 const list=earlier(r),before=list.filter(x=>dates.indexOf(snap(x))>at),picked=historyPicked.get(r.id);
 const status=state==='loading'?'<p class="historyStatus" role="status">Loading history</p>':state==='error'?'<p class="historyStatus historyError" role="status">Could not load history</p>':before.length?(picked&&data.has(picked)&&!list.some(x=>snap(x)===picked)?'<p class="historyStatus" role="status"><span>Not in the snapshot checked</span>: '+safe(dateLabel(picked))+'</p>':''):'<p class="historyStatus" role="status">No earlier record</p>'+(checked.length?'<p class="smallnote"><span>Snapshots checked</span>: '+safe(checked.length>3?checked.slice(0,3).map(dateLabel).join(', ')+' … ('+checked.length+')':checked.map(dateLabel).join(', '))+'</p>':'');
 const buttons=list.length?'<div class="historyList">'+list.map(x=>'<button class="outline" data-history="'+x.id+'" data-origin="'+r.id+'">'+ic('compare')+safe(dateLabel(snap(x)))+'</button>').join('')+'</div>':'';
 const unread=older.filter(v=>!data.has(v));
 const pick=unread.length&&state!=='loading'?'<label class="historyPick"><span>Check another snapshot</span><select data-history-pick="'+safe(r.id)+'"><option value="" selected disabled>Choose a snapshot</option>'+unread.map(v=>'<option value="'+safe(v)+'">'+safe(dateLabel(v))+'</option>').join('')+'</select></label>':'';
 return status+buttons+pick;
}
function historyDraw(r){
 const d=document.querySelector('details.historyBox[data-history-of="'+CSS.escape(r.id)+'"]');
 if(d?.open){d.querySelector('.historyBody').innerHTML=historyBody(r);HildeI18n.localize(d,s.ui)}
}
async function historyLoad(r,day){
 historyState.set(r.id,'loading');historyDraw(r);
 try{await loadSnapshot(day);historyState.delete(r.id)}catch{historyState.set(r.id,'error')}
 historyDraw(r);
}
document.addEventListener('toggle',e=>{
 const d=e.target;if(!(d instanceof HTMLDetailsElement)||!d.open||!d.dataset.historyOf)return;
 const r=records.get(d.dataset.historyOf);if(!r)return;
 const prev=dates[dates.indexOf(snap(r))+1];
 if(prev&&!data.has(prev)&&historyState.get(r.id)!=='loading')historyLoad(r,prev);else historyDraw(r);
},true);
function showDetail(r,open=true){
 s.detail=r.id;persist();
 const body=$('.dialogBody'),kept=!open&&body.querySelector('details.modelPageBox')?.open,history=!open&&body.querySelector('details.historyBox')?.open; // a redraw keeps an opened setup page and history open
 body.innerHTML='<div class="drawerHead"><div><span class="eyelabel">'+safe(r.section)+'</span><h2>'+branded(r,safe(r.name))+'</h2></div><button class="square" data-act="close" aria-label="Close">'+ic('close')+'</button></div><div class="tagLine">'+statusTag(r)+'<span class="pill">'+safe(r.lang)+'</span><span class="pill">'+safe(r.mode)+'</span></div><p class="drawerMeta">'+[r.track,r.setup||r.tag].filter(Boolean).map(safe).join(' / ')+(has(r.date)?' / <span>'+safe(r.when||'Experiment date')+'</span> '+safe(runDay(r.date)):'')+'</p>'+metricGrid(r,false)+detailsDl(r)+sourceLinks(r)+(textOnlyGraph(r)?'':historyBox(r,history))+'<div class="modalFooter">'+(textOnlyGraph(r)?'':'<button class="primary" data-toggle-detail="'+r.id+'">'+ic('compare')+(s.ids.includes(r.id)?'Remove from selection':'Add to comparison')+'</button>')+'<button class="outline" data-act="share">'+ic('link')+' Copy record link</button></div>';
 body.querySelector('.modalFooter')?.insertAdjacentHTML('afterbegin',decEntry(r));
 body.querySelector('.modalFooter')?.insertAdjacentHTML('beforebegin',modelPageBox(r));
 if(kept){const d=body.querySelector('details.modelPageBox');if(d)d.open=true}
 HildeI18n.localize(body,s.ui);
 if(open&&!$('#modal').open)$('#modal').showModal();
}
function comparable(list){
 if(list.length<2)return 'single';
 if(list.every(r=>r.match===list[0].match&&r.ref===list[0].ref&&r.file===list[0].file))return 'history';
 return list.every(r=>r.status==='Published'&&r.sig&&r.sig===list[0].sig&&r.track===list[0].track&&r.section===list[0].section&&r.n===list[0].n&&snap(r)===snap(list[0]))?'aligned':'separate'
}
function compareNotice(list){
 const code=comparable(list);
 const messages={single:'Select another record or an earlier version of this record for a side by side view.',history:'These are snapshots of the same source record. Its presence in both snapshots does not establish a rerun.',aligned:'Samples and recorded input conditions match. Statistical significance and equivalent cost or latency conditions have not been established.',separate:'Direct comparability is unverified. Samples, inputs, protocols, versions or run status may differ. Each record is shown separately.'};
 return '<div class="notice '+(code==='aligned'||code==='single'?'neutral':'')+'">'+ic('info')+' '+messages[code]+'</div>'
}
function emptySelection(what){return '<div class="panel empty"><strong>'+what+' needs at least one selected record.</strong>Use the checkboxes beside model names in the results table.<br><button class="textLink" data-goto="results">Browse results '+ic('arrow')+'</button></div>'}
function compareView(){
 // history on demand, as in the details (historyButtons was removed on 30 Nov and Compare still called it: Ümit's
 // Model Atlas brief, zeki #23305)
 const list=selected();return '<div class="topline"><h2>Compare <span class="count">'+list.length+'</span></h2><div class="actions"><button class="outline" data-act="share">'+ic('link')+' Copy link</button><button class="outline" data-goto="results">'+ic('table')+' Select records</button></div></div>'+(list.length?compareNotice(list)+'<div class="board">'+list.map(r=>'<article class="recCard"><div class="compareHead"><span class="eyelabel">'+safe(dateLabel(snap(r)))+'</span><button class="square" data-remove="'+r.id+'" aria-label="'+safe(r.name)+' remove from selection">'+ic('close')+'</button></div><h3>'+branded(r,safe(r.name))+'</h3><p class="smallnote">'+[r.section,r.track,r.setup||r.tag].filter(Boolean).map(safe).join(' / ')+'</p>'+statusTag(r)+'<p class="drawerMeta">'+safe(r.lang)+' / '+safe(r.mode)+' / '+(has(r.n)?fmtNum(r.n)+' '+safe(r.unit):'Sample unspecified')+'</p>'+metricGrid(r,true)+'<details><summary class="textLink">Method, findings and limitations</summary>'+detailsDl(r)+'</details>'+sourceLinks(r)+historyBox(r,false)+'</article>').join('')+'</div><p><button class="primary" data-goto="drafts">Open drafts '+ic('arrow')+'</button></p>':emptySelection('Compare'))
}
const englishTrack=r=>r.track;
function englishConfig(r){const value=r.setup||r.tag||'';return value===r.track||value===r.name?'':value}
const englishName=r=>r.name;
function primaryClaim(r){
 if(r.status!=='Published')return r.status.toLowerCase();
 if(r.verdict)return 'published improvement verdict: '+r.verdict;
 if(has(r.acc))return (r.acc*100).toFixed(1)+'% accuracy';
 if(has(r.risk))return r.risk.toFixed(1)+'/100 risk judgement';
 if(has(r.norm))return r.norm.toFixed(1)+'/100 normalized score';
 if(has(r.err))return r.err.toFixed(2)+' PR';
 if(r.lowMetric&&has(r.lowMetric.value))return r.lowMetric.label.toLowerCase()+' '+fmtNum(r.lowMetric.value,r.lowMetric.digits??2)+(r.lowMetric.unit||'');
 if(has(r.exact))return (r.exact*100).toFixed(1)+'% exact match';
 return 'no numeric outcome reported';
}
function xLength(t){return Array.from(t.replace(/https?:\/\/\S+/g,'x'.repeat(23))).length}
function draftText(list){
 const scope=comparable(list);
 const caution=scope==='history'?'These are source snapshots of the same record. They do not establish a rerun.':scope==='aligned'?'The recorded sample and input conditions match. A difference alone does not establish a significant lead.':list.length===1?'This observation applies only to the published setup and sample.':'The records have different or unverified conditions. A direct ranking is unsupported.';
 const claims=list.map(r=>{
   const sample=has(r.n)?' (n = '+r.n.toLocaleString('en-US')+')':'';
   const config=englishConfig(r);
   return englishName(r)+(config&&config!==r.name?' ['+config.replace('questions/request','questions/request')+']':'')+' on '+englishTrack(r)+sample+' — '+primaryClaim(r)+'. Snapshot '+snap(r)+'. '+fileURL(r);
 });
 const xs=list.map(r=>{
   const warn=scope==='history'?'Same source record. A rerun is unconfirmed.':scope==='aligned'?'Matched input conditions. Significance untested here.':'Results apply to this setup. Direct comparison unverified.';
   let setup=englishConfig(r);
   if(setup===r.name||setup===r.track)setup='';
   const fixed=' '+warn+' '+fileURL(r);
   const record=[englishName(r)+(setup?' ('+setup+')':''),englishTrack(r),primaryClaim(r),has(r.n)?'n='+r.n:null,snap(r)].filter(Boolean);
   let statement=record.join(' · ')+'.';
   if(xLength(statement+fixed)>280){record[0]=r.name;statement=record.join(' · ')+'.'}
   if(xLength(statement+fixed)>280){const remaining=280-xLength(fixed)-xLength(record.slice(1).join(' · '))-7;record[0]=Array.from(r.name).slice(0,Math.max(5,remaining)).join('')+'…';statement=record.join(' · ')+'.'}
   return statement+fixed
 });
 if(list.length>1){
   const sameFile=uniq(list.map(r=>fileURL(r))).length===1;
   const sameTrack=uniq(list.map(r=>r.track)).length===1;
   const shared=sameTrack?englishTrack(list[0])+' · ':'';
   const parts=list.map(r=>(sameTrack?'':englishTrack(r)+' · ')+englishName(r)+(englishConfig(r)?' ('+englishConfig(r)+')':'')+' '+primaryClaim(r)+(sameFile?'':' ['+snap(r)+'] '+fileURL(r)));
   const note=scope==='history'?'Same record across snapshots. A rerun is unconfirmed.':scope==='aligned'?'Matched input conditions. No significance claim.':'Direct comparability is unverified.';
   const joint=shared+parts.join('. ')+'. '+note+(sameFile?' '+fileURL(list[0]):'');
   if(xLength(joint)<=280)xs.splice(0,xs.length,joint);
 }
 return {summary:claims.join('\n\n')+'\n\n'+caution,posts:xs}
}
const edited=new Map();
function draftView(){
 const list=selected();
 if(!list.length)return '<div class="topline"><h2>Research drafts</h2></div>'+emptySelection('Drafting');
 const drafts=draftText(list);const key=s.ids.join(',');
 function editor(id,title,content,post){
 const txt=edited.get(key+'#'+id)??content;
 return '<article class="noteCard"><div class="noteHead"><h3>'+safe(title)+'</h3><button class="outline" data-copy="'+id+'">'+ic('copy')+' Copy</button></div><textarea class="editor" id="'+id+'" aria-label="'+safe(title)+'" data-edit="'+safe(key+'#'+id)+'" lang="en">'+safe(txt)+'</textarea>'+(post?'<span class="sub" id="len'+id+'">'+xLength(txt)+' / 280</span>':'')+'</article>'
 }
 return '<div class="topline"><h2>Research drafts</h2><button class="outline" data-goto="compare">'+ic('compare')+' Selected records ('+list.length+')</button></div>'+compareNotice(list)+'<div class="stack">'+editor('summary','Finding summary',drafts.summary,false)+drafts.posts.map((t,i)=>editor('post'+i,'X draft'+(drafts.posts.length>1?' · '+(i+1)+' / '+drafts.posts.length:''),t,true)).join('')+'</div>'
}
// Every decision (Ümit #16874, #16875; jevgammon #16940): Backgammon's decision browser, with the fields, filters and
// wording of the old page (backgammon/decisions/, its decisions.js), read on demand from jevgammon's export in
// backgammon/decisions/: index.json, <dataset>/<setup>/<page>.json.gz (50 decisions each) and, for the filters,
// <dataset>/<setup>/risk.json.gz. It is Backgammon's Decisions panel; the address keeps dd (dataset), ds (setup slug),
// dp (page), dr (position class), dc (risk call), db (stake band) and dk (close choice), and #d<id> scrolls to a decision.
const decKeys=['dd','ds','dp','dr','dc','db','dk'];
const decRoot='backgammon/'; // decisions/ (the browser's files) and data/manifest.json (the footer line)
let decLast=null, decShown=new Map(); // the view and decisions on screen, for the PNG exports
const decFiles=new Map(), decWaiting=new Map(), decContexts=new Map(), decContextText=new Map();
let decReturn=null, decHash=decodeURIComponent(location.hash.slice(1)), decTop=false; // the results the reader came from; where to scroll
function isDecisionPanel(){return s.section==='Backgammon'&&s.panel==='Decisions'}
// its words in Turkish (locales/tr.js, hildeTurkishDecisions); L for text, Lh for HTML whose {0}, {1}… are HTML already
const decWord=m=>s.ui==='tr'&&window.hildeTurkishDecisions?.[m]||m;
const L=(m,...a)=>decWord(m).replace(/\{(\d)\}/g,(_,i)=>a[i]);
const Lh=(m,...a)=>safe(decWord(m)).replace(/\{(\d)\}/g,(_,i)=>a[i]);
const decNum=(x,d)=>{const t=Math.abs(x).toFixed(d);return s.ui==='tr'?t.replace('.',','):t};
const decSigned=(x,d)=>(x>0?'+':x<0?'\u2212':'')+decNum(x,d);
const decFixed=(x,d)=>(x<0?'\u2212':'')+decNum(x,d);
const decCount=n=>Number(n).toLocaleString(s.ui==='tr'?'tr-TR':'en-US');
const decPlural=(n,word)=>L('{0} '+word+(n===1?'':'s'),decCount(n));
const decNm=text=>'<span class="nil">'+safe(text)+'</span>';
const decKind={risk:'Risk pays',safety:'Safety pays',none:'No trade-off'};
const decCall={right_risk:'right risk',wrong_risk:'wrong risk',needless:'needless risk',missed:'missed risk',right_safety:'right safety'};
const decCallCode={right_risk:'rr',wrong_risk:'wr',needless:'nr',missed:'mr',right_safety:'rs'};
const decBand={s:'small (below 0.02)',m:'medium (0.02 to 0.08)',b:'big (above 0.08)'};
const decSources={decision:'decision-model probability',logprobs:'letter probability',choice_only:'none (the model names one play)'};
const decCloseLabel='Probabilities over plays, not sampled reasoning.';
// GitHub Pages hands a .gz file over as it is; a server that sends it with Content-Encoding: gzip hands over the JSON
async function decFetch(url){
 const res=await fetch(url);if(!res.ok)throw Error(url+': HTTP '+res.status);
 const bytes=new Uint8Array(await res.arrayBuffer());
 const text=bytes[0]===0x1f&&bytes[1]===0x8b?await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text():new TextDecoder().decode(bytes);
 return url.endsWith('.txt')?text:JSON.parse(text);
}
// a file once loaded, kept; its error is shown once, then it is tried again; while it loads, done() runs when it arrives
function decGet(path,done=decRedraw){
 const url=decRoot+path,v=decFiles.get(url);
 if(v===undefined){decFiles.set(url,null);decWaiting.set(url,new Set());decFetch(url).catch(e=>({error:e.message})).then(x=>{decFiles.set(url,x);const w=decWaiting.get(url);decWaiting.delete(url);w.forEach(f=>f())})}
 if(!v){decWaiting.get(url).add(done);return null}
 if(v.error)decFiles.delete(url);
 return v;
}
function decRedraw(){if(s.view==='results'&&isDecisionPanel()){render();persist()}}
function decContext(hash){
 if(!decContexts.has(hash))decContexts.set(hash,decFetch(decRoot+'decisions/contexts/'+encodeURIComponent(hash)+'.txt').then(t=>{decContextText.set(hash,t);return t},e=>{decContexts.delete(hash);throw e}));
 return decContexts.get(hash);
}
// the board from the mover's side: the mover at the bottom, moving 24 -> 1 (top right, along the top to the left, down,
// along the bottom to the right) and bearing off on the right
const decBoard=(()=>{
 const P=32,R=15,BAR=30,FRAME=8,TRAY=40,BAND=18,H=150,GAP=34,LEFT=FRAME,MID=FRAME+6*P,RIGHT=MID+BAR,EDGE=RIGHT+6*P,WIDTH=EDGE+FRAME+TRAY,TOP=BAND+6,BOTTOM=TOP+2*H+GAP,HEIGHT=BOTTOM+6+BAND;
 const pointX=p=>p<=6?EDGE-(p-.5)*P:p<=12?MID-(p-6.5)*P:p<=18?LEFT+(p-12.5)*P:RIGHT+(p-18.5)*P;
 function checkers(x,n,mine,fromTop,base){
  const cls=mine?'ck-me':'ck-opp',shown=Math.min(n,5);let out='';
  for(let k=0;k<shown;k++){const y=fromTop?base+R+k*2*R:base-R-k*2*R;out+='<circle class="ck '+cls+'" cx="'+x+'" cy="'+y+'" r="'+(R-1)+'"/>';if(k===shown-1&&n>5)out+='<text class="ck-count '+cls+'-text" x="'+x+'" y="'+(y+4)+'">'+n+'</text>'}
  return out;
 }
 function die(x,y,value){
  const size=26,q=size/4,spots={1:[[2,2]],2:[[1,1],[3,3]],3:[[1,1],[2,2],[3,3]],4:[[1,1],[3,1],[1,3],[3,3]],5:[[1,1],[3,1],[2,2],[1,3],[3,3]],6:[[1,1],[3,1],[1,2],[3,2],[1,3],[3,3]]}[value]||[];
  return '<rect class="die" x="'+x+'" y="'+y+'" width="'+size+'" height="'+size+'" rx="4"/>'+spots.map(([i,j])=>'<circle class="pip" cx="'+(x+i*q)+'" cy="'+(y+j*q)+'" r="2.6"/>').join('');
 }
 return d=>{
  const {points,bar,off}=d.board,barX=MID+BAR/2,midY=TOP+H+GAP/2,trayX=EDGE+FRAME+4,trayW=TRAY-4,dx=RIGHT+3*P;
  let g='<rect class="bd-frame" x="0" y="'+BAND+'" width="'+(EDGE+FRAME)+'" height="'+(BOTTOM-BAND+6)+'" rx="6"/><rect class="bd-felt" x="'+LEFT+'" y="'+TOP+'" width="'+6*P+'" height="'+(BOTTOM-TOP)+'"/><rect class="bd-felt" x="'+RIGHT+'" y="'+TOP+'" width="'+6*P+'" height="'+(BOTTOM-TOP)+'"/><rect class="bd-tray" x="'+trayX+'" y="'+BAND+'" width="'+trayW+'" height="'+(BOTTOM-BAND+6)+'" rx="4"/>';
  for(let p=1;p<=24;p++){
   const x=pointX(p),top=p>=13,tip=top?TOP+H:BOTTOM-H,base=top?TOP:BOTTOM,n=points[p-1];
   g+='<path class="bd-point '+(p%2?'bd-a':'bd-b')+'" d="M'+(x-P/2)+' '+base+'L'+(x+P/2)+' '+base+'L'+x+' '+tip+'Z"/><text class="bd-num" x="'+x+'" y="'+(top?BAND-5:HEIGHT-4)+'">'+p+'</text>';
   if(n)g+=checkers(x,Math.abs(n),n>0,top,base);
  }
  if(bar[1])g+=checkers(barX,bar[1],false,false,midY-4);
  if(bar[0])g+=checkers(barX,bar[0],true,true,midY+4);
  for(let k=0;k<off[1];k++)g+='<rect class="ck-off ck-opp" x="'+(trayX+5)+'" y="'+(TOP+2+k*7)+'" width="'+(trayW-10)+'" height="6" rx="1.5"/>';
  for(let k=0;k<off[0];k++)g+='<rect class="ck-off ck-me" x="'+(trayX+5)+'" y="'+(BOTTOM-8-k*7)+'" width="'+(trayW-10)+'" height="6" rx="1.5"/>';
  if(off[1])g+='<text class="bd-label" x="'+(trayX+trayW/2)+'" y="'+(midY-10)+'">'+off[1]+'</text>';
  g+='<text class="bd-label" x="'+(trayX+trayW/2)+'" y="'+(midY+4)+'">'+safe(L('off'))+'</text>';
  if(off[0])g+='<text class="bd-label" x="'+(trayX+trayW/2)+'" y="'+(midY+18)+'">'+off[0]+'</text>';
  g+=die(dx-30,midY-13,d.dice[0])+die(dx+4,midY-13,d.dice[1])+'<text class="bd-label bd-side" x="'+(LEFT+3*P)+'" y="'+(midY+4)+'">'+safe(L('you move 24 \u2192 1'))+'</text>';
  const label=L("Board from the mover's side, the mover at the bottom: dice {0}; on the bar: you {1}, opponent {2}; borne off: you {3}, opponent {4}; pip count: you {5}, opponent {6}.",d.dice.join('-'),bar[0],bar[1],off[0],off[1],d.pips[0],d.pips[1]);
  return '<svg class="bd" viewBox="0 0 '+WIDTH+' '+HEIGHT+'" role="img" aria-label="'+safe(label)+'">'+g+'</svg>';
 };
})();
function decPlays(d){
 const tag=(cls,text)=>'<span class="decTag '+cls+'">'+safe(L(text))+'</span>';
 const num=(x,html)=>'<td class="num" data-v="'+(x===null?'':x)+'">'+html+'</td>';
 const rows=d.plays.map((p,k)=>{
  const marks=[];
  if(k===d.chosen)marks.push(d.invalid?tag('decTagRandom','random play (invalid answer)'):tag('decTagChosen',d.program?'played':"model's choice"));
  if(p.loss===0||k===d.best)marks.push(tag('decTagBest',"engine's best"));
  if(d.close&&(k===d.close.c1||k===d.close.c2))marks.push(tag('decTagClose',k===d.close.c1?'most likely':'second most likely'));
  const cls=[k===d.chosen?'isChosen':'',k===d.best?'isBest':''].filter(Boolean).join(' ');
  return '<tr data-order="'+k+'"'+(cls?' class="'+cls+'"':'')+'><td class="decLetter">'+(p.letter===null?'':safe(p.letter))+'</td><td class="decPlay" data-t="'+safe(p.notation)+'"><code>'+safe(p.notation)+'</code>'+(marks.length?'<span class="decMarks">'+marks.join(' ')+'</span>':'')+'</td>'+num(p.equity,p.equity===null?decNm(L('not scored')):decSigned(p.equity,3))+num(p.loss,p.loss===null?decNm(L('not scored')):decFixed(p.loss,3))+num(p.probability,p.probability===null?decNm('\u2014'):decNum(100*p.probability,1)+'%')+num(p.hitting_rolls,p.hitting_rolls===null?'':p.hitting_rolls)+'<td class="decDesc" lang="en">'+safe(p.description)+'</td></tr>';
 }).join('');
 const probNote=d.program?'This player is a program and gives no probabilities.':d.probability_source==='choice_only'?'This setup names one play and gives no probability; its recorded 1.0 is not a confidence.':d.probability_source===null?'No probabilities were recorded for this decision.':d.group_size?'A dash: the play was not in the request that decided.':'';
 const groupNote=!d.group_size||d.program?'':L(d.prompt&&d.prompt.format==='letters'?' The plays were sent in groups of {0}, each lettered from A in its own request, and the group winners were then compared in a further request.':' The plays were sent in groups of {0}, and the group winners were then compared in a further request.',decCount(d.group_size));
 const th=(label,n)=>'<th scope="col" aria-sort="none"'+(n?' class="num"':'')+'><button class="sortHead" data-dec-sort title="'+safe(L('Sort by this column'))+'">'+safe(L(label))+'</button></th>';
 return '<p class="decSwipe">'+safe(L('Swipe for more columns \u2192'))+'</p><div class="decPlaysWrap"><table class="decPlays"><caption>'+safe(L(d.program?'{0}, in the order shown to the player':'{0}, in the order shown to the model',decPlural(d.plays.length,'legal play')))+'</caption><thead class="tableHead"><tr>'+th('Letter')+th('Play')+th('Engine equity',1)+th('Equity lost',1)+th('Model probability',1)+th('Opponent hits (of 36)',1)+th('Consequences, as shown')+'</tr></thead><tbody>'+rows+'</tbody></table></div><p class="decPngLine"><button class="outline" data-dec-png>'+safe(L('Download PNG'))+'</button></p><p class="decNote">'+safe(L("Engine equity: GNUbg 2-ply, cubeless, for the side to move. Equity lost: the best play's equity minus this play's.")+groupNote+(probNote?' '+L(probNote):''))+'</p>';
}
// a play table's head sorts it: ascending, descending, then the order shown to the model
function decSort(b){
 const th=b.closest('th'),body=th.closest('table').tBodies[0],col=[...th.parentNode.children].indexOf(th),state=th.getAttribute('aria-sort');
 const next=state==='ascending'?'descending':state==='descending'?'none':'ascending',sign=next==='ascending'?1:-1;
 th.parentNode.querySelectorAll('th').forEach(h=>h.setAttribute('aria-sort','none'));th.setAttribute('aria-sort',next);
 const key=r=>{const c=r.cells[col];return c.dataset.v===undefined?(c.dataset.t??c.textContent).trim().toLowerCase():c.dataset.v===''?null:Number(c.dataset.v)};
 [...body.rows].sort((a,b)=>{
  if(next==='none')return a.dataset.order-b.dataset.order;
  const x=key(a),y=key(b);if(x===null||y===null)return x===y?0:x===null?1:-1;
  return sign*(typeof x==='number'?x-y:x.localeCompare(y,'en',{numeric:true}))||a.dataset.order-b.dataset.order;
 }).forEach(r=>body.append(r));
}
function decPrompt(d){
 if(d.program)return '<p class="decSmall">'+safe(L('This player is a program; it gets no prompt.'))+'</p>';
 const prompt=d.prompt;
 if(!prompt)return '<p class="decSmall">'+decNm(L('Not recorded'))+' '+safe(L('The prompt of this decision is not in the prompt store yet.'))+'</p>';
 const pre=text=>'<pre class="decPre" lang="en">'+safe(text)+'</pre>',label=text=>'<p class="decLabel">'+safe(text)+'</p>';
 let h='<p class="decSmall">'+safe(L(prompt.format==='letters'?'Chat request: a system prompt and one user message with lettered options.':'Decision request: the state text and the options as a list of choices.'))+(s.ui==='tr'?' '+safe(L('The texts are in English, as sent.')):'')+'</p>';
 if(prompt.context){const text=decContextText.get(prompt.context);h+='<details class="decContext" data-hash="'+safe(prompt.context)+'"'+(text?' data-loaded="1"':'')+'><summary>'+safe(L('Rules text shared by every prompt (shown above the turn text)'))+'</summary>'+pre(text||L('Loading…'))+'</details>'}
 const n=prompt.requests.length;
 prompt.requests.forEach((r,i)=>{
  if(n>1)h+='<h5 class="decRequest">'+safe(L('Request {0} of {1}',i+1,n))+'</h5>';
  (r.system_prefix||[]).forEach((block,j)=>{h+='<details class="decSystem"><summary>'+safe(L('System block {0}, sent before the system prompt',j+1))+'</summary>'+pre(block)+'</details>'});
  if(r.system)h+='<details class="decSystem"><summary>'+safe(L('System prompt'))+'</summary>'+pre(r.system)+'</details>';
  h+=label(L(prompt.format==='letters'?'User message, after the rules text':'State, after the rules text'))+pre(r.text);
  if(r.instructions)h+=label(L('Instructions'))+pre(r.instructions);
  if(r.options)h+=label(L('Options sent, in this order ({0})',decCount(r.options.length)))+'<ol class="decOptions" lang="en">'+r.options.map(([notation,description])=>'<li><code>'+safe(notation)+'</code> '+safe(description)+'</li>').join('')+'</ol>';
 });
 return h;
}
function decRiskText(d){
 if(!d.risk)return decNm(L(d.invalid?'invalid answer: not classified':'not scored'));
 const kind='<span class="decTag decKind-'+safe(d.risk.class)+'">'+safe(L(decKind[d.risk.class]))+'</span>';
 if(d.risk.class==='none')return kind+' '+safe(L('every legal play leaves the same number of hitting rolls'));
 const band=d.risk.band?L(d.risk.class==='risk'?' ({0} stake)':' ({0} equity lost)',L(d.risk.band)):'';
 const robust=d.risk.call_robust!==d.risk.call?L('; at the 0.02 margin: {0}',L(decCall[d.risk.call_robust]||'No trade-off')):'';
 return kind+' '+safe(L(decCall[d.risk.call]||'')+', '+L('stake {0}',decFixed(d.risk.stake,3))+band+robust);
}
// Close choices (Method spec 2026-10-24 §9): p1, p2 and both candidate plays of an eligible decision
function decCloseText(d){
 if(!d.close)return decNm(L('N/A: no full probability distribution for this decision'));
 const c=d.close,play=p=>(p.letter?safe(p.letter)+': ':'')+'<code>'+safe(p.notation)+'</code>';
 return (c.close?'<strong>'+safe(L('yes'))+'</strong>':safe(L('no')))+': p1 '+decFixed(c.p1,4)+' ('+play(d.plays[c.c1])+'), p2 '+decFixed(c.p2,4)+' ('+play(d.plays[c.c2])+'); p1 + p2 '+decFixed(c.p1+c.p2,4)+'. <span class="decSmall">'+safe(L(decCloseLabel))+'</span>';
}
function decFacts(d,dataset){
 const rows=[],add=(term,html)=>rows.push('<dt>'+safe(L(term))+'</dt><dd>'+html+'</dd>');
 const play=p=>(p.letter?safe(p.letter)+': ':'')+'<code>'+safe(p.notation)+'</code>',lost=p=>p.loss===null?'':safe(L(', equity lost {0}',decFixed(p.loss,3)));
 add('Dice',safe(d.dice.join('-')));
 add('Pip count',safe(L('you {0}, opponent {1}',decCount(d.pips[0]),decCount(d.pips[1]))));
 add('Phase',safe(d.tag?L(d.phase)+' \u00b7 '+L(d.tag):L(d.phase)));
 add('Side',safe(L(d.side)));
 const chosen=d.chosen===null?null:d.plays[d.chosen];
 if(d.invalid)add('Answer',safe(L('invalid'))+(chosen?Lh('; the runner played {0} at random','<code>'+safe(chosen.notation)+'</code>'):''));
 else if(chosen)add(d.program?'Played':"Model's choice",play(chosen)+lost(chosen));
 if(d.best!==null)add("Engine's best",'<code>'+safe(d.plays[d.best].notation)+'</code>');
 if(d.risk&&has(d.risk.best_safe)){const p=d.plays[d.risk.best_safe];add('Best safe play',Lh('{0}, {1} hitting rolls','<code>'+safe(p.notation)+'</code>',decCount(p.hitting_rolls))+lost(p))}
 add('Risk call',decRiskText(d));
 if(!d.program&&d.league!==null)add('Close choice',decCloseText(d));
 if(!d.program){
  add('Option groups',safe(d.group_size?L('split into groups of {0}; the group winners were compared',decCount(d.group_size)):L('all plays in one request')));
  add('Probability',safe(d.probability_source?L(decSources[d.probability_source]||d.probability_source):L('none recorded')));
 }
 if(has(d.request_seconds))add('Request time',safe(decNum(d.request_seconds,1)+' s'));
 if(d.retry_seconds)add('Retry and wait time',safe(decNum(d.retry_seconds,1)+' s'));
 if(has(d.cost_usd))add('Cost',safe('$'+decNum(d.cost_usd,4)));
 add('Version',safe(dataset.version));
 return '<dl class="decFacts">'+rows.join('')+'</dl>';
}
function decLink(changes){const keep=s;s={...s,...changes};const q=serialize();s=keep;return '?'+q}
function decCard(d,v){
 const where=[L(v.dataset.label),d.league===null?L('position {0}',d.id):L('game {0}',d.game),L('turn {0}',d.turn_no)].join(' \u00b7 ');
 const link=decLink({dp:d._page||v.p,dr:'all',dc:'all',db:'all',dk:'all'})+'#d'+encodeURIComponent(d.id);
 const flag=d.invalid?'<p class="decFlag">'+safe(L(d.chosen===null?"Invalid answer: no play was chosen; it does not count as the model's choice.":"Invalid answer: the runner played a random legal play; it does not count as the model's choice."))+'</p>':'';
 return '<article class="decCard" id="d'+safe(d.id)+'"><div class="decCardHead"><h3><a href="'+safe(link)+'" data-dec-link>'+safe(L('Decision {0}',d.id))+'</a></h3><p class="sub">'+safe(where)+'</p></div>'+flag+'<div class="decTopRow"><figure class="decBoard">'+decBoard(d)+'</figure>'+decFacts(d,v.dataset)+'</div><section><h4>'+safe(L('Legal plays'))+'</h4>'+decPlays(d)+'</section><details class="decSeen"><summary>'+safe(L('Position as the model saw it'))+'</summary>'+decPrompt(d)+'</details></article>';
}
function decResolve(idx){
 const dataset=idx.datasets.find(x=>x.id===s.dd)||idx.datasets[0];
 const setup=dataset.setups.find(x=>x.slug===s.ds)||dataset.setups.find(x=>x.decisions>0)||dataset.setups[0];
 const r=['risk','safety','none'].includes(s.dr)?s.dr:'all',cc=setup?.risk?.close;
 const v={d:dataset.id,s:setup?setup.slug:'',p:Math.max(1,s.dp||1),r,c:r!=='none'&&Object.values(decCallCode).includes(s.dc)?s.dc:'all',b:r!=='none'&&['s','m','b'].includes(s.db)?s.db:'all',k:cc&&cc.close+cc.other>0&&['close','other'].includes(s.dk)?s.dk:'all',dataset,setup,total:0,pages:0};
 Object.assign(s,{dd:v.d,ds:v.s,dr:v.r,dc:v.c,db:v.b,dk:v.k});
 return v;
}
const decFiltered=v=>v.r!=='all'||v.c!=='all'||v.b!=='all'||v.k!=='all';
// the risk marks of every decision of a setup, [page, id, class r/s/n, call rr/wr/nr/mr/rs, band s/m/b, close 1/0]:
// the band is the stake for Risk pays decisions and the equity lost for needless risks (B6.3)
function decMatches(rows,v){
 const code={risk:'r',safety:'s',none:'n'}[v.r],close={close:1,other:0}[v.k];
 return rows.filter(([,,cls,call,band,cc])=>cls!==null&&(!code||cls===code)&&(v.c==='all'||call===v.c)&&(v.b==='all'||band===v.b)&&(close===undefined||cc===close));
}
function decPager(v,size){
 if(!v.pages)return '';
 const first=(v.p-1)*size+1,last=Math.min(v.p*size,v.total);
 return '<nav class="decPager" aria-label="'+safe(L('Pages'))+'"><button class="outline" data-dec-step="-1"'+(v.p<=1?' disabled':'')+'>'+safe(L('\u2190 Previous'))+'</button><label class="decPage">'+safe(L('Page'))+' <input type="number" inputmode="numeric" min="1" max="'+v.pages+'" value="'+v.p+'" data-dec="dp" aria-label="'+safe(L('Page number'))+'"> '+safe(L('of {0}',decCount(v.pages)))+'</label><button class="outline" data-dec-step="1"'+(v.p>=v.pages?' disabled':'')+'>'+safe(L('Next \u2192'))+'</button><span class="decInView">'+safe(L('decisions {0}\u2013{1} of {2}',decCount(first),decCount(last),decCount(v.total))+(decFiltered(v)?L(' (filtered)'):''))+'</span></nav>';
}
function decControls(v,idx){
 const opt=(list,cur)=>list.map(([k,l])=>'<option value="'+safe(k)+'"'+(k===cur?' selected':'')+'>'+safe(l)+'</option>').join('');
 const field=(title,key,options,off)=>'<label class="field"><span class="fieldTitle">'+safe(L(title))+'</span><select data-dec="'+key+'"'+(off?' disabled':'')+'>'+options+'</select></label>';
 const rc=v.setup?.risk||{},calls=rc.calls||{},cc=rc.close||{close:0,other:0},hasClose=cc.close+cc.other>0,n=x=>' ('+decCount(x||0)+')';
 const method='<button class="textLink" data-panel="Method" data-anchor="risk">'+safe(L('Method'))+'</button>',closeMethod='<button class="textLink" data-panel="Method" data-anchor="close-choices">'+safe(L('Method'))+'</button>';
 return '<div class="decControls">'+field('Dataset','dd',opt(idx.datasets.map(x=>[x.id,L(x.label)]),v.d))
  +field('Setup','ds',opt(v.dataset.setups.map(x=>[x.slug,x.name+' ('+(x.decisions?decPlural(x.decisions,'decision'):L('none scored yet'))+')']),v.s))
  +field('Position class','dr',opt([['all',L('All decisions')],...Object.entries(decKind).map(([k,l])=>[k,L(l)+n(rc[k])])],v.r))
  +field('Risk call','dc',opt([['all',L('Any risk call')],...Object.entries(decCallCode).map(([k,c])=>[c,L(decCall[k])+n(calls[k])])],v.c),v.r==='none')
  +field('Stake, or equity lost by a needless risk','db',opt([['all',L('Any size')],...Object.entries(decBand).map(([k,l])=>[k,L(l)])],v.b),v.r==='none')
  +field('Close choice','dk',opt(hasClose?[['all',L('All decisions')],['close',L('Close choices ({0})',decCount(cc.close))],['other',L('Not close choices ({0})',decCount(cc.other))]]:[['all',L('N/A: no full probability distribution')]],v.k),!hasClose)
  +'</div><p class="decNote"><span class="pill">'+safe(L(v.dataset.badge))+'</span></p>'+(v.dataset.note?'<p class="decNote">'+safe(L(v.dataset.note))+'</p>':'')
  +'<p class="decNote">'+Lh('Position class, stake and risk call as defined in {0}; hit risk only: gammon risk and priming are not in it.',method)+'</p>'
  +(v.k!=='all'?'<p class="decNote">'+Lh('Close choice: the second most likely play has at least half the probability of the first ({0}). Each decision shows p1, p2 and both plays.',closeMethod)+' '+safe(L(decCloseLabel))+'</p>':'');
}
function decisionsView(){
 const links=[['Disagreements','Where models disagree'],['Phases','Phases'],['Compare plays','Compare']].filter(([p])=>panelNames().includes(p));
 const head='<div class="topline"><div><span class="eyelabel">'+safe(L('Every decision'))+'</span><h2>'+safe(L('What did each model see, and what did it play?'))+'</h2></div><div class="actions"><button class="outline" data-dec-page-png>'+safe(L('Export page as PNG'))+'</button><button class="outline" data-dec-back>'+ic('left')+' '+safe(L('Back to results'))+'</button></div></div>'+(links.length?'<nav class="decLinks" aria-label="'+safe(L('More on decisions'))+'">'+links.map(([p,t])=>'<button class="textLink" data-panel="'+safe(p)+'">'+safe(L(t))+'</button>').join('')+'</nav>':'');
 const about='<details class="decAbout"><summary>'+safe(L('About this page'))+'</summary><p>'+safe(L("Every scored decision, 50 to a page: the board, the position exactly as the model saw it, every legal play with its consequences, the engine's equity for each play, the equity the chosen play lost and the model's probability where it gives one. Click a column header to sort a play table."))+'</p></details>';
 // the whole view is in the reader's language already: the page-wide translation (HildeI18n) leaves it alone
 const version=decVersionText(),wrap=body=>'<div class="decView" data-verbatim>'+head+body+about+(version?'<p class="decVersion">'+safe(version)+'</p>':'')+'</div>',status=html=>'<p class="decStatus" role="status">'+html+'</p>';
 const idx=decGet('decisions/index.json');
 if(!idx)return wrap(status('<span class="decLoading">'+safe(L('Loading…'))+'</span>'));
 if(idx.error)return wrap(status('<span class="decError">'+safe(L('Could not load the list of decisions ({0}).',idx.error))+'</span>'));
 if(!idx.datasets.length)return wrap(status(decNm(L('Analysis pending'))));
 const v=decResolve(idx),size=idx.page_size;
 const panel=(line,list='')=>wrap('<section class="panel decPanel">'+decControls(v,idx)+decPager(v,size)+'</section>'+status(line)+list+(list?'<div class="decPagerBottom">'+decPager(v,size)+'</div>':''));
 if(!v.setup||!v.setup.decisions)return panel(decNm(L('Analysis pending'))+' '+safe(L('No decision of this setup has been scored yet.')));
 const page=pg=>decGet('decisions/'+encodeURIComponent(v.d)+'/'+encodeURIComponent(v.s)+'/'+pg+'.json.gz');
 let decisions=null,fail=null;
 if(decFiltered(v)){
  const rows=decGet('decisions/'+encodeURIComponent(v.d)+'/'+encodeURIComponent(v.s)+'/risk.json.gz');
  if(rows?.error)fail=rows.error;
  else if(rows){
   const hits=decMatches(rows,v);v.total=hits.length;v.pages=Math.ceil(hits.length/size);v.p=Math.min(v.p,Math.max(1,v.pages));
   const slice=hits.slice((v.p-1)*size,v.p*size),wanted=uniq(slice.map(([pg])=>pg)),docs=wanted.map(page);
   fail=docs.find(x=>x?.error)?.error||null;
   if(!fail&&docs.every(Boolean)){const byId=new Map(docs.flatMap((doc,k)=>doc.decisions.map(d=>[String(d.id),{...d,_page:wanted[k]}])));decisions=slice.map(([,id])=>byId.get(String(id))).filter(Boolean)}
  }
 }else{
  v.total=v.setup.decisions;v.pages=v.setup.pages;v.p=Math.min(v.p,Math.max(1,v.pages));
  const doc=page(v.p);if(doc?.error)fail=doc.error;else if(doc)decisions=doc.decisions;
 }
 s.dp=v.p;
 if(fail)return panel('<span class="decError">'+safe(L('Could not load this page of decisions ({0}).',fail))+'</span>');
 if(!decisions)return panel('<span class="decLoading">'+safe(L('Loading…'))+'</span>');
 decLast=v;decShown=new Map(decisions.map(d=>[String(d.id),d]));
 const invalid=decisions.filter(d=>d.invalid).length;
 return panel(safe(v.total===0?L('{0}: no decision matches these filters.',v.setup.name):L('{0}: page {1} of {2}, {3}, {4} on this page ({5} in all {6}).',v.setup.name,decCount(v.p),decCount(v.pages),decPlural(decisions.length,'decision'),decPlural(invalid,'invalid answer'),decPlural(v.setup.invalid,'invalid answer'),decCount(v.setup.decisions))),'<div class="decList">'+decisions.map(d=>decCard(d,v)).join('')+'</div>');
}
// after a redraw: to the decision the address names once it is in, else to the top of what the reader asked for
function decAfter(){
 const target=decHash&&document.getElementById(decHash);
 if(target){decHash='';decTop=false;target.scrollIntoView();return}
 if(decTop==='entry')scrollTo(0,0);else if(decTop==='page')$('.decPanel')?.scrollIntoView({block:'start'});
 if(!$('.decLoading'))decTop=false; // once more when the page is in
}
// a results row's drawer: 'Every decision' when the row's setup has its decisions in the export
function decEntry(r){
 const m=/^backgammon\/models\/([^/]+)\/([^/]+)\/$/.exec(r.page||'');if(!m)return '';
 const idx=decGet('decisions/index.json',()=>{if($('#modal').open&&s.detail===r.id)showDetail(r,false)});
 return idx?.datasets?.some(x=>x.id===m[1]&&x.setups.some(y=>y.slug===m[2]))?'<button class="outline" data-dec-open="'+safe(m[1])+'" data-dec-slug="'+safe(m[2])+'">'+ic('board')+' '+safe(L('Every decision'))+'</button>':'';
}
function decOpen(dataset,slug){
 if(!isDecisionPanel())decReturn={state:{...s},y:scrollY};
 closeModal();
 const league=/^League (\d+)$/.exec(s.track); // from the table's own button: the league in view
 Object.assign(s,{view:'results',section:'Backgammon',panel:'Decisions',detail:'',dd:dataset||(league?'league-'+league[1]:''),ds:slug||'',dp:1,dr:'all',dc:'all',db:'all',dk:'all'});
 decHash='';decTop='entry';render();persist(true);
}
function decBack(){
 const back=decReturn;decReturn=null;
 s=back?{...back.state,ui:s.ui}:{...s,panel:'Results',track:'',page:1};
 Object.assign(s,{dd:'',ds:'',dp:1,dr:'all',dc:'all',db:'all',dk:'all'});
 decHash='';render();persist(true);scrollTo(0,back?back.y:0);
 if(back?.state.detail&&records.has(back.state.detail))showDetail(records.get(back.state.detail));
}
function decGo(next){Object.assign(s,next);decHash='';decTop='page';render();persist(true)}
function decSet(key,value){
 if(key!=='dp')return decGo({[key]:value,dp:1,...(key==='dd'?{ds:''}:{})});
 const p=parseInt(value,10);if(p)decGo({dp:p});
}
function decClick(b){
 const d=b.dataset;
 if(d.decOpen!==undefined)decOpen(d.decOpen,d.decSlug);
 else if(d.decStep)decGo({dp:s.dp+Number(d.decStep)});
 else if(d.decBack!==undefined)decBack();
 else if(d.decSort!==undefined)decSort(b);
 else if(d.decPng!==undefined)decPng.run(b,()=>decPng.table(b.closest('.decCard')));
 else if(d.decPagePng!==undefined)decPng.run(b,decPng.page);
 else return false;
 return true;
}
// a decision's own link (its page, no filters, #d<id>) stays in the page
document.addEventListener('click',e=>{
 const a=e.target.closest('a[data-dec-link]');if(!a||e.button||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
 e.preventDefault();history.pushState(null,'',a.href);s=fromURL();decHash=decodeURIComponent(location.hash.slice(1));render();persist();
});
document.addEventListener('toggle',e=>{
 const box=e.target;if(!box.matches?.('details.decContext')||!box.open||box.dataset.loaded)return;
 const out=box.querySelector('pre');
 decContext(box.dataset.hash).then(t=>{out.textContent=t;box.dataset.loaded='1'},err=>{out.textContent=L('Could not load the rules text ({0}).',err.message)});
},true);
window.addEventListener('popstate',()=>{decHash=decodeURIComponent(location.hash.slice(1))});
window.addEventListener('hashchange',()=>{if(isDecisionPanel()){decHash=decodeURIComponent(location.hash.slice(1));decAfter()}});
// PNG exports as on the old page (its png.js, Can, 23 Oct 2026): 'Download PNG' under each decision's plays table, the table
// with every column and row, the headings above it and its note under it; 'Export page as PNG', the whole page, its
// scrolling boxes opened, in parts of at most 16,000 pixels. In small type under each: league, rows shown, filters and
// sort, the results version, theme and address. No library: the page is read box by box (background, borders, rounding,
// inset rules) and line by line (each line of text where the browser placed it, in its font and colour); SVG is drawn as
// an image.
const decPng=(()=>{
 const LIMIT=16000,PAD=16,px=v=>parseFloat(v)||0;
 const clear=c=>!c||c==='transparent'||/^rgba\(.*,\s*0\)$/.test(c)||/\/\s*0\)$/.test(c);
 const ALIGN={right:'right',end:'right','-webkit-right':'right',center:'center','-webkit-center':'center'};
 const SVG_PROPS=['fill','stroke','stroke-width','stroke-dasharray','stroke-linecap','stroke-linejoin','opacity','fill-opacity','stroke-opacity','font-family','font-size','font-weight','font-style','text-anchor','dominant-baseline','display','visibility','paint-order','letter-spacing'];
 const fontOf=cs=>cs.fontStyle+' '+cs.fontWeight+' '+cs.fontSize+' '+cs.fontFamily;
 const transform=(t,cs)=>cs.textTransform==='uppercase'?t.toUpperCase():cs.textTransform==='lowercase'?t.toLowerCase():cs.textTransform==='capitalize'?t.replace(/(^|\s)(\S)/g,(_,a,b)=>a+b.toUpperCase()):t;
 function splitTop(v){const out=[];let depth=0,from=0;for(let i=0;i<v.length;i++){if(v[i]==='(')depth++;else if(v[i]===')')depth--;else if(v[i]===','&&!depth){out.push(v.slice(from,i).trim());from=i+1}}out.push(v.slice(from).trim());return out}
 // the first linear gradient of a background-image: {angle, stops: [[colour, 0..1]]}; a repeating one in its first colour
 function gradient(value){
  const m=value.match(/(repeating-)?linear-gradient\(/);if(!m)return null;
  let i=m.index+m[0].length,depth=0;const start=i;
  for(;i<value.length;i++){if(value[i]==='(')depth++;else if(value[i]===')'){if(!depth)break;depth--}}
  const parts=splitTop(value.slice(start,i)),SIDES={'to top':0,'to right':90,'to bottom':180,'to left':270};let angle=180;
  if(parts[0] in SIDES)angle=SIDES[parts.shift()];else if(/^-?[\d.]+deg$/.test(parts[0]))angle=parseFloat(parts.shift());else if(/^-?[\d.]+turn$/.test(parts[0]))angle=360*parseFloat(parts.shift());else if(/^to /.test(parts[0]))parts.shift();
  const stops=parts.map(p=>{const x=p.match(/^(.*?\)|[#\w-]+)(?:\s+(-?[\d.]+)%)?/);return x?[x[1],x[2]===undefined?null:Number(x[2])/100]:null}).filter(Boolean);
  if(!stops.length)return null;
  const rad=angle*Math.PI/180;
  if(m[1])return {angle:rad,stops:[[stops[0][0],0],[stops[0][0],1]]};
  stops.forEach((x,k)=>{if(x[1]===null)x[1]=stops.length===1?0:k/(stops.length-1)});
  return {angle:rad,stops};
 }
 // drawing steps for an element and everything in it, in viewport coordinates, read in one go
 function read(root){
  const ops=[],range=document.createRange(),rectOf=(node,a,b)=>{range.setStart(node,a);range.setEnd(node,b);return range.getBoundingClientRect()};
  function box(el,cs,st){
   if(cs.visibility==='hidden')return;
   for(const r of cs.display==='inline'?[...el.getClientRects()]:[el.getBoundingClientRect()]){
    if(r.width<=0||r.height<=0)continue;
    const rr=cs.borderTopLeftRadius,rad=Math.min(rr.endsWith('%')?px(rr)/100*Math.min(r.width,r.height):px(rr),r.width/2,r.height/2);
    const at={x:r.left,y:r.top,w:r.width,h:r.height,rad,clip:st.clip,alpha:st.alpha};
    if(!clear(cs.backgroundColor))ops.push({k:'box',fill:cs.backgroundColor,...at});
    if(cs.backgroundImage!=='none'){const g=gradient(cs.backgroundImage);if(g)ops.push({k:'grad',g,...at})}
    if(cs.boxShadow!=='none')splitTop(cs.boxShadow).filter(x=>/\binset\b/.test(x)).forEach(x=>{
     const colour=(x.match(/(rgba?\([^)]*\)|color\([^)]*\)|#[0-9a-f]+)/i)||[])[1];
     const [ox=0,oy=0,blur=0,spread=0]=(x.replace(/(rgba?|color)\([^)]*\)/g,'').match(/-?[\d.]+px/g)||[]).map(px);
     if(!colour||clear(colour)||blur)return;
     const strip=(x,y,w,h)=>ops.push({k:'box',fill:colour,x,y,w,h,rad:0,clip:st.clip,alpha:st.alpha});
     if(ox>0)strip(r.left,r.top,ox,r.height);if(ox<0)strip(r.right+ox,r.top,-ox,r.height);if(oy>0)strip(r.left,r.top,r.width,oy);if(oy<0)strip(r.left,r.bottom+oy,r.width,-oy);
     if(!ox&&!oy&&spread>0)ops.push({k:'ring',colour,lw:spread,...at,x:r.left+spread/2,y:r.top+spread/2,w:r.width-spread,h:r.height-spread});
    });
    const sides=['Top','Right','Bottom','Left'].map(x=>({w:cs['border'+x+'Style']==='none'||cs['border'+x+'Style']==='hidden'?0:px(cs['border'+x+'Width']),c:cs['border'+x+'Color']}));
    if(rad>0&&sides.every(x=>x.w===sides[0].w&&x.c===sides[0].c)&&sides[0].w>0&&!clear(sides[0].c)){const lw=sides[0].w;ops.push({k:'ring',colour:sides[0].c,lw,...at,x:r.left+lw/2,y:r.top+lw/2,w:r.width-lw,h:r.height-lw,rad:Math.max(0,rad-lw/2)})}
    else{
     const [t,rt,b,l]=sides,strip=(x,X,y,w,h)=>{if(x.w>0&&!clear(x.c))ops.push({k:'box',fill:x.c,x:X,y,w,h,rad:0,clip:st.clip,alpha:st.alpha})};
     strip(t,r.left,r.top,r.width,t.w);strip(b,r.left,r.bottom-b.w,r.width,b.w);strip(l,r.left,r.top,l.w,r.height);strip(rt,r.right-rt.w,r.top,rt.w,r.height);
    }
   }
  }
  function text(node,cs,st){
   const data=node.data,first=data.search(/\S/);
   if(first<0||cs.visibility==='hidden')return;
   const end=data.trimEnd().length;range.setStart(node,first);range.setEnd(node,end);
   const lines=[...range.getClientRects()].filter(r=>r.width>0&&r.height>0);if(!lines.length)return;
   // where each line starts: the first character whose box sits on that line (a binary search per line break); line
   // boxes may overlap when the line height is tight, so a line is told by its top, half-way to the next one
   const starts=[first],topAt=k=>{for(let j=k;j<end;j++){const r=rectOf(node,j,j+1);if(r.width>0||r.height>0)return r.top}return Infinity};
   let prev=lines[0].top;
   for(let i=1;i<lines.length;i++){
    if(lines[i].top<=prev+1)continue;
    const cut=(prev+lines[i].top)/2;prev=lines[i].top;
    let lo=starts[starts.length-1]+1,hi=end;
    while(lo<hi){const mid=(lo+hi)>>1;if(topAt(mid)>cut)hi=mid;else lo=mid+1}
    if(lo<end&&lo>starts[starts.length-1])starts.push(lo);
   }
   starts.push(end);
   const pre=/^(pre|pre-wrap|break-spaces)$/.test(cs.whiteSpace),align=ALIGN[cs.textAlign]||'left',font=fontOf(cs);
   for(let i=0;i+1<starts.length;i++){
    const seg=data.slice(starts[i],starts[i+1]),lead=seg.search(/\S/);if(lead<0)continue;
    const a=starts[i]+lead,z=starts[i]+seg.trimEnd().length,r0=rectOf(node,a,a+1),r1=rectOf(node,z-1,z);
    let t=data.slice(a,z);t=pre?t.replace(/\t/g,'    '):t.replace(/\s+/g,' ');
    ops.push({k:'text',text:transform(t,cs),x0:r0.left,x1:Math.max(r1.right,r0.right),top:r0.top,h:r0.height,font,colour:cs.color,align,ls:cs.letterSpacing,under:st.under,clip:st.clip,alpha:st.alpha});
   }
  }
  function pseudo(el,cs,which,st){
   const ps=getComputedStyle(el,which),m=ps.content&&ps.content.match(/^"((?:[^"\\]|\\.)*)"$/);
   if(!m||!m[1].trim()||ps.display==='none'||/absolute|fixed/.test(ps.position)||ps.visibility==='hidden')return;
   range.selectNodeContents(el);
   const rects=[...range.getClientRects()].filter(r=>r.width>0&&r.height>0),r=el.getBoundingClientRect(),ref=which==='::after'?rects[rects.length-1]:rects[0];
   const x=which==='::after'?(ref?ref.right:r.right-px(cs.paddingRight)):r.left+px(cs.borderLeftWidth)+px(cs.paddingLeft);
   ops.push({k:'text',text:transform(m[1].replace(/\\(.)/g,'$1'),ps),x0:x,x1:null,top:ref?ref.top:r.top,h:ref?ref.height:r.height,font:fontOf(ps),colour:ps.color,align:'left',ls:ps.letterSpacing,under:null,clip:st.clip,alpha:st.alpha});
  }
  function control(el,cs,st){
   const r=el.getBoundingClientRect();if(!r.width||!r.height||cs.visibility==='hidden')return;
   const type=(el.type||'').toLowerCase();
   if(type==='checkbox'||type==='radio'){
    const sz=Math.min(r.width,r.height);
    ops.push({k:'ring',colour:cs.color,lw:1,x:r.left+.5,y:r.top+.5,w:sz-1,h:sz-1,rad:type==='radio'?sz/2:3,clip:st.clip,alpha:st.alpha});
    if(el.checked)ops.push({k:'box',fill:cs.accentColor==='auto'?cs.color:cs.accentColor,x:r.left+3,y:r.top+3,w:sz-6,h:sz-6,rad:type==='radio'?sz/2:2,clip:st.clip,alpha:st.alpha});
    return;
   }
   const value=el.tagName==='SELECT'?(el.selectedOptions[0]?.text||''):(el.value||el.placeholder||'');if(!value)return;
   const left=r.left+px(cs.borderLeftWidth)+px(cs.paddingLeft),size=px(cs.fontSize),right=r.right-px(cs.borderRightWidth)-px(cs.paddingRight)-(el.tagName==='SELECT'?size:0);
   ops.push({k:'text',text:value.replace(/\s+/g,' ').trim(),x0:left,x1:right,top:r.top+(r.height-size*1.2)/2,h:size*1.2,font:fontOf(cs),colour:cs.color,align:'left',ls:cs.letterSpacing,under:null,clip:{x1:left,y1:r.top,x2:right,y2:r.bottom},alpha:st.alpha,fit:false});
   if(el.tagName==='SELECT')ops.push({k:'text',text:'\u25BE',x0:right+size*.2,x1:null,top:r.top+(r.height-size*1.2)/2,h:size*1.2,font:fontOf(cs),colour:cs.color,align:'left',ls:'normal',under:null,clip:st.clip,alpha:st.alpha});
  }
  function svg(el,cs,st){
   const r=el.getBoundingClientRect();if(!r.width||!r.height||cs.visibility==='hidden')return;
   const clone=el.cloneNode(true),from=[el,...el.querySelectorAll('*')];
   [clone,...clone.querySelectorAll('*')].forEach((c,i)=>{const x=getComputedStyle(from[i]);SVG_PROPS.forEach(p=>c.style.setProperty(p,x.getPropertyValue(p)))});
   clone.setAttribute('width',r.width);clone.setAttribute('height',r.height);clone.style.setProperty('display','block');
   ops.push({k:'svg',markup:new XMLSerializer().serializeToString(clone),x:r.left,y:r.top,w:r.width,h:r.height,clip:st.clip,alpha:st.alpha});
  }
  function walk(el,st){
   const cs=getComputedStyle(el);if(cs.display==='none')return;
   const alpha=st.alpha*px(cs.opacity===''?'1':cs.opacity);if(alpha<=0)return;
   st={...st,alpha};box(el,cs,st);
   const tag=el.tagName;
   if(tag==='svg'){svg(el,cs,st);return}
   if(tag==='IMG'||tag==='CANVAS'){
    const r=el.getBoundingClientRect(),ok=tag==='CANVAS'||(el.complete&&el.naturalWidth&&new URL(el.currentSrc||el.src,location.href).origin===location.origin);
    if(ok&&r.width&&r.height&&cs.visibility!=='hidden')ops.push({k:'img',el,x:r.left,y:r.top,w:r.width,h:r.height,clip:st.clip,alpha});
    return;
   }
   if(tag==='SELECT'||tag==='INPUT'||tag==='TEXTAREA'){control(el,cs,st);return}
   if(/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|OPTION)$/.test(tag))return;
   if(/underline/.test(cs.textDecorationLine))st={...st,under:clear(cs.textDecorationColor)?cs.color:cs.textDecorationColor};
   if(el!==root&&(cs.overflowX!=='visible'||cs.overflowY!=='visible')){
    const r=el.getBoundingClientRect(),c={x1:r.left+px(cs.borderLeftWidth),y1:r.top+px(cs.borderTopWidth),x2:r.right-px(cs.borderRightWidth),y2:r.bottom-px(cs.borderBottomWidth)};
    st={...st,clip:st.clip?{x1:Math.max(c.x1,st.clip.x1),y1:Math.max(c.y1,st.clip.y1),x2:Math.min(c.x2,st.clip.x2),y2:Math.min(c.y2,st.clip.y2)}:c};
    if(st.clip.x2<=st.clip.x1||st.clip.y2<=st.clip.y1)return;
   }
   pseudo(el,cs,'::before',st);
   for(const n of tag==='DETAILS'&&!el.open?[el.querySelector(':scope > summary')].filter(Boolean):el.childNodes){if(n.nodeType===Node.ELEMENT_NODE)walk(n,st);else if(n.nodeType===Node.TEXT_NODE)text(n,cs,st)}
   pseudo(el,cs,'::after',st);
  }
  walk(root,{clip:null,alpha:1,under:null});range.detach();return ops;
 }
 async function images(ops){
  await Promise.all(ops.filter(o=>o.k==='svg').map(o=>new Promise(resolve=>{const url=URL.createObjectURL(new Blob([o.markup],{type:'image/svg+xml'})),img=new Image();img.onload=()=>{o.img=img;resolve()};img.onerror=()=>resolve();img.src=url;o.url=url})));
 }
 function draw(ctx,ops,dx,dy){
  for(const o of ops){
   ctx.save();ctx.globalAlpha=o.alpha;
   if(o.clip){ctx.beginPath();ctx.rect(o.clip.x1+dx,o.clip.y1+dy,o.clip.x2-o.clip.x1,o.clip.y2-o.clip.y1);ctx.clip()}
   if(o.k==='box'||o.k==='grad'){
    if(o.k==='box')ctx.fillStyle=o.fill;
    else{
     const cx=o.x+dx+o.w/2,cy=o.y+dy+o.h/2,sx=Math.sin(o.g.angle),sy=-Math.cos(o.g.angle),half=(Math.abs(o.w*sx)+Math.abs(o.h*sy))/2;
     const g=ctx.createLinearGradient(cx-sx*half,cy-sy*half,cx+sx*half,cy+sy*half);
     try{o.g.stops.forEach(([c,p])=>g.addColorStop(Math.min(1,Math.max(0,p)),c))}catch{ctx.restore();continue}
     ctx.fillStyle=g;
    }
    ctx.beginPath();if(o.rad>0)ctx.roundRect(o.x+dx,o.y+dy,o.w,o.h,o.rad);else ctx.rect(o.x+dx,o.y+dy,o.w,o.h);ctx.fill();
   }else if(o.k==='ring'){
    ctx.strokeStyle=o.colour;ctx.lineWidth=o.lw;ctx.beginPath();if(o.rad>0)ctx.roundRect(o.x+dx,o.y+dy,o.w,o.h,o.rad);else ctx.rect(o.x+dx,o.y+dy,o.w,o.h);ctx.stroke();
   }else if(o.k==='text'){
    ctx.font=o.font;ctx.letterSpacing=o.ls==='normal'?'0px':o.ls;ctx.fillStyle=o.colour;
    const m=ctx.measureText(o.text),asc=m.fontBoundingBoxAscent,desc=m.fontBoundingBoxDescent,base=o.top+dy+(o.h-asc-desc)/2+asc,room=o.x1===null?Infinity:o.x1-o.x0;
    let x=o.x0+dx,w=m.width;
    if(w>room+1&&o.fit!==false)w=room+1;
    else if(Math.abs(w-room)>1&&room!==Infinity){if(o.align==='right')x=o.x1+dx-w;else if(o.align==='center')x=o.x0+dx+(room-w)/2}
    ctx.textAlign='left';ctx.textBaseline='alphabetic';
    if(w<m.width)ctx.fillText(o.text,x,base,w);else ctx.fillText(o.text,x,base);
    if(o.under){ctx.fillStyle=o.under;ctx.fillRect(x,base+Math.max(1,desc*.35),w,Math.max(1,Math.round(asc/14)))}
   }else if(o.k==='svg'||o.k==='img'){const img=o.k==='svg'?o.img:o.el;if(img)ctx.drawImage(img,o.x+dx,o.y+dy,o.w,o.h)}
   ctx.restore();
  }
 }
 function wrapLines(ctx,text,width){const out=[];let line='';for(const word of text.split(/\s+/).filter(Boolean)){const next=line?line+' '+word:word;if(line&&ctx.measureText(next).width>width){out.push(line);line=word}else line=next}if(line)out.push(line);return out}
 // one image (or several, split at LIMIT pixels): a heading, the region read from the page, notes, then the small-type lines
 async function compose({ops,region,bg,head=[],notes=[],foot=[],pad=PAD,scale=2,minWidth=560}){
  const root=getComputedStyle(document.documentElement),colour={text:root.getPropertyValue('--ink').trim(),text2:root.getPropertyValue('--dim').trim(),edge:root.getPropertyValue('--line').trim()};
  const sans=getComputedStyle(document.body).fontFamily,width=Math.ceil(Math.max(region.w+2*pad,minWidth)),measure=document.createElement('canvas').getContext('2d');
  const block=(lines,font,size,step,c)=>{measure.font=font+' '+size+'px '+sans;const rows=lines.flatMap(l=>wrapLines(measure,l,width-2*PAD));return {rows,font:font+' '+size+'px '+sans,step,colour:c,height:rows.length*step}};
  const blocks={head:block(head,'700',15,21,colour.text),notes:block(notes,'400',12.5,18,colour.text2),foot:block(foot,'400',11.5,16,colour.text2)};
  const headH=blocks.head.rows.length?PAD+blocks.head.height+6:pad,notesH=blocks.notes.rows.length?10+blocks.notes.height:0,footH=blocks.foot.rows.length?14+blocks.foot.height+PAD:pad;
  const height=Math.ceil(headH+region.h+notesH+footH);
  scale=Math.min(scale,32000/width);
  await images(ops);
  const slice=Math.floor(Math.min(LIMIT,2e8/(width*scale))/scale),parts=Math.max(1,Math.ceil(height/slice)),canvases=[];
  for(let p=0;p<parts;p++){
   const top=p*slice,h=Math.min(slice,height-top),canvas=document.createElement('canvas');
   canvas.width=Math.round(width*scale);canvas.height=Math.round(h*scale);
   const ctx=canvas.getContext('2d');ctx.scale(scale,scale);ctx.translate(0,-top);ctx.fillStyle=bg;ctx.fillRect(0,top,width,h);
   const text=(b,y)=>{ctx.font=b.font;ctx.fillStyle=b.colour;ctx.textBaseline='alphabetic';b.rows.forEach((row,i)=>ctx.fillText(row,PAD,y+(i+1)*b.step-b.step*.3))};
   if(blocks.head.rows.length)text(blocks.head,PAD-2);
   draw(ctx,ops,pad-region.x,headH-region.y);
   let y=headH+region.h;
   if(blocks.notes.rows.length){text(blocks.notes,y+6);y+=notesH}
   if(blocks.foot.rows.length){ctx.fillStyle=colour.edge;ctx.fillRect(PAD,y+7,width-2*PAD,1);text(blocks.foot,y+12)}
   canvases.push(canvas);
  }
  ops.forEach(o=>o.url&&URL.revokeObjectURL(o.url));
  return canvases;
 }
 async function save(canvases,name){
  for(let i=0;i<canvases.length;i++){
   const blob=await new Promise(resolve=>canvases[i].toBlob(resolve,'image/png')),a=document.createElement('a');
   a.href=URL.createObjectURL(blob);a.download=canvases.length>1?name+'-part-'+(i+1)+'-of-'+canvases.length+'.png':name+'.png';
   document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
   if(i+1<canvases.length)await new Promise(resolve=>setTimeout(resolve,400));
  }
 }
 const slug=t=>String(t).toLowerCase().normalize('NFKD').replace(/[^\w.]+/g,'-').replace(/^-+|-+$/g,'').slice(0,60);
 const clean=t=>String(t).replace(/\s+/g,' ').trim();
 const theme=()=>L(document.documentElement.dataset.theme==='light'?'Light background':'Dark background');
 const site=()=>L('Model Atlas · Backgammon'),title=()=>L('What did each model see, and what did it play?');
 const version=()=>decVersionText().replace(/\.$/,'');
 function backgroundOf(el){for(let x=el;x;x=x.parentElement){const c=getComputedStyle(x).backgroundColor;if(!clear(c))return c}return getComputedStyle(document.documentElement).getPropertyValue('--paper').trim()||'#fff'}
 // the dataset, setup, filters and page in view (the old page's pngView)
 function filters(){
  const v=decLast;if(!v)return [];
  const call=Object.keys(decCallCode).find(k=>decCallCode[k]===v.c);
  return [L('Setup: {0}',v.setup?v.setup.name:''),v.r!=='all'&&L('Position class: {0}',L(decKind[v.r])),call&&L('Risk call: {0}',L(decCall[call])),v.b!=='all'&&L('Stake, or equity lost by a needless risk: {0}',L(decBand[v.b])),v.k!=='all'&&L('Close choice: {0}',L({close:'close choices',other:'not close choices (full distribution)'}[v.k])),v.pages&&L('page {0} of {1}',decCount(v.p),decCount(v.pages))].filter(Boolean);
 }
 const filterLine=()=>{const f=filters();return L('Filters: {0}',f.length?f.join(' · '):L('none'))};
 // one decision's plays table; the file is named as on the old page: backgammon-decisions-decision-<id>-<league>-game-<n>-turn-<n>-legal-plays
 async function table(card){
  const t=card.querySelector('table.decPlays'),d=decShown.get(card.id.slice(1)),v=decLast;
  t.classList.add('decPngCapture');let ops,region;
  try{
   const rects=[t.getBoundingClientRect(),t.caption?.getBoundingClientRect()].filter(r=>r&&r.width),x1=Math.min(...rects.map(r=>r.left)),y1=Math.min(...rects.map(r=>r.top));
   region={x:x1,y:y1,w:Math.max(...rects.map(r=>r.right))-x1,h:Math.max(...rects.map(r=>r.bottom))-y1};ops=read(t);
  }finally{t.classList.remove('decPngCapture')}
  const th=t.querySelector('thead th[aria-sort="ascending"],thead th[aria-sort="descending"]');
  const sort=th?L('sorted by "{0}", {1}',clean(th.textContent),L(th.getAttribute('aria-sort'))):L("rows in the page's order");
  const head=[site(),[title(),clean(card.querySelector('.decCardHead h3').textContent)+' · '+clean(card.querySelector('.decCardHead .sub').textContent),L('Legal plays')].join(' · ')];
  const foot=[L(v.dataset.label)+' · '+L('{0} rows shown',decCount(t.tBodies[0].rows.length)),filterLine()+' · '+sort,[version(),theme()].filter(Boolean).join(' · '),location.origin+location.pathname+location.search+'#'+card.id];
  const canvases=await compose({ops,region,bg:backgroundOf(t.closest('.decPlaysWrap')),head,notes:[clean(card.querySelector('.decNote').innerText)],foot});
  await save(canvases,'backgammon-decisions-'+slug('Decision '+d.id+' · '+v.dataset.label+' · '+(d.league===null?'position '+d.id:'game '+d.game)+' · turn '+d.turn_no+' Legal plays'));
 }
 // the whole page as shown, its scrolling boxes opened to their full height
 async function page(){
  const doc=document.documentElement,sx=scrollX,sy=scrollY,wraps=[...document.querySelectorAll('.decPlaysWrap')].map(w=>[w,w.scrollLeft]);
  doc.classList.add('decPngPage');let ops,region;
  try{wraps.forEach(([w])=>{w.scrollLeft=0});const top=doc.getBoundingClientRect();region={x:top.left,y:top.top,w:doc.clientWidth,h:doc.scrollHeight};ops=read(document.body)}
  finally{doc.classList.remove('decPngPage');wraps.forEach(([w,left])=>{w.scrollLeft=left});scrollTo(sx,sy)}
  const foot=[L('{0} · the page as shown at {1} px wide · {2}',title(),doc.clientWidth,theme()),filterLine(),version(),location.href].filter(Boolean);
  const canvases=await compose({ops,region,bg:backgroundOf(document.body),head:[site()],foot,pad:0,minWidth:0,scale:doc.clientWidth<=800?2:1.5});
  await save(canvases,'backgammon-page-decisions-'+(doc.dataset.theme==='light'?'light':'dark')+'-'+doc.clientWidth+'px');
 }
 async function run(button,job){
  if(button.getAttribute('aria-busy')==='true')return;
  button.setAttribute('aria-busy','true');
  try{await job()}catch(error){console.warn('PNG export failed:',error)}finally{button.removeAttribute('aria-busy')}
 }
 return {table,page,run};
})();
// the old page's footer line, from Backgammon's own manifest (backgammon/data/manifest.json: results hash, data time);
// the engine and its depth are the old build's own words (jevgammon tools/site/pages.py version_line)
function decVersionText(){
 const m=decGet('data/manifest.json'),t=/^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})Z$/.exec(m?.data_as_of||'');
 if(!t||!m.results)return '';
 const day=new Intl.DateTimeFormat(s.ui==='tr'?'tr-TR':'en-GB',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(t[1]+'T12:00:00Z'));
 return L('Results {0}, updated {1}; scored by GNU Backgammon 1.08, 2-ply.',m.results,day+', '+t[2]+':'+t[3]+' UTC');
}
function render(){
 if(dates.length&&!data.has(s.snapshot)){loadSnapshot(s.snapshot).then(()=>render());return} // chosen before it arrived
 alignSubject();
 renderNav();
 if(!panelNames().includes(s.panel))s.panel='Results';
 const f=filtered();
 $('#publicationTabs').innerHTML=s.view==='results'?publicationTabs():'';
 if(!isDecisionPanel())decReturn=null;
 else if(s.view==='results'){$('#workspace').innerHTML=decisionsView();applyLanguage();decAfter();return}
 $('#workspace').innerHTML=s.view==='results'?'<div class="workgrid'+(isRecordPanel()?' single':'')+'">'+(isRecordPanel()?'':'<aside class="sidebar guideSide"><h2>Source</h2>'+renderField('Source snapshot','snapshot',dates,null)+'<button class="outline" data-act="share">'+ic('link')+' Copy link</button><button class="outline" data-act="version">'+ic('copy')+' Copy this version</button>'+(s.snapshot!==dates[0]?'<button class="outline" data-newest="1">'+ic('clock')+' Open latest</button>':'')+'</aside>')+'<div class="mainCol">'+(isRecordPanel()?(()=>{liftedPick='';const surface=resultSurface(f);return (s.section==='BugBench'?'':'<div class="filterArea'+(filtersOpen?' open':'')+'">'+cohortTabs(f)+'<div class="pickRow">'+filterToggle()+liftedPick+'</div></div>')+filterChips()+resultNote(f)+surface+readerSources()})():reader())+'</div></div>':s.view==='compare'?compareView():draftView();
 applyLanguage();
 if(s.view==='results'&&!isRecordPanel())showAnchor();
}
function sourceDialog(){
 const list=dates.map(v=>'<li><span>'+dateLabel(v)+'</span><span>'+ext('data/'+v+'.json','Atlas JSON')+' · '+ext(revisionURL(v),'Exact revision')+'</span></li>').join('');
 $('.dialogBody').innerHTML='<div class="drawerHead"><div><span class="eyelabel">Hilde Research</span><h2>Sources</h2></div><button class="square" data-act="close" aria-label="Close">'+ic('close')+'</button></div><p class="sourceNote">Each observation links to an immutable source file and the published benchmark. Dates identify source snapshots.</p><ul class="sourceList">'+sections.map(v=>'<li><strong>'+safe(v)+'</strong>'+ext(benchPage(v),'Benchmark page')+'</li>').join('')+'</ul><h3>Source snapshots</h3><p class="sourceNote"><a href="data/index.json" target="_blank">Public JSON index for agents</a></p><ul class="sourceList">'+list+'</ul><p class="sourceNote">Snapshot coverage varies by date. Select a snapshot to see its published records.</p>';
 HildeI18n.localize($('.dialogBody'),s.ui);
 $('#modal').showModal()
}
function openView(view){closeModal();s.detail='';s.view=view;render();persist(true)}
function togglePick(id){if(!records.has(id))return;s.ids=s.ids.includes(id)?s.ids.filter(v=>v!==id):[...s.ids,id]}
async function copy(t){
 try{await navigator.clipboard.writeText(t);toast('Copied.')}catch{
 const el=document.createElement('textarea');el.value=t;($('#modal').open?$('.dialogBody'):document.body).append(el);el.select();let ok=false;try{ok=document.execCommand('copy')}catch{}if(ok){el.remove();toast('Copied.')}else{el.setAttribute('aria-label','Text to copy');toast('Text selected. Use your device’s copy command.')}
 }
}
// the text behind a "?": on hover with a mouse, on a tap or click (again to close), by keyboard; Escape, a tap elsewhere and scrolling close it. It lies on the page itself, so the list's scrolling box can't cut it off
let tipPinned=null;
function hideTip(){document.getElementById('tipBox')?.remove();document.querySelectorAll('.tipBtn[aria-expanded=true]').forEach(b=>{b.setAttribute('aria-expanded','false');b.removeAttribute('aria-describedby')});tipPinned=null}
function showTip(b){
 hideTip();const box=document.createElement('div');box.id='tipBox';box.setAttribute('role','tooltip');box.textContent=s.ui==='tr'?HildeI18n.translate(b.dataset.tip):b.dataset.tip;document.body.append(box);
 b.setAttribute('aria-expanded','true');b.setAttribute('aria-describedby','tipBox');
 const at=b.getBoundingClientRect(),w=box.offsetWidth,h=box.offsetHeight;
 box.style.left=Math.max(8,Math.min(at.left+at.width/2-w/2,document.documentElement.clientWidth-w-8))+'px';box.style.top=(at.bottom+8+h>innerHeight&&at.top-8-h>0?at.top-8-h:at.bottom+8)+'px';
}
const tipOf=e=>e.target.closest?.('.tipBtn');
document.addEventListener('pointerover',e=>{if(e.pointerType==='mouse'&&!tipPinned&&tipOf(e))showTip(tipOf(e))});
document.addEventListener('pointerout',e=>{if(e.pointerType==='mouse'&&!tipPinned&&tipOf(e))hideTip()});
document.addEventListener('focusin',e=>{if(!tipPinned&&tipOf(e)?.matches(':focus-visible'))showTip(tipOf(e))});
document.addEventListener('focusout',e=>{if(tipOf(e))hideTip()});
document.addEventListener('click',e=>{const b=tipOf(e),was=tipPinned;hideTip();if(b&&b!==was){showTip(b);tipPinned=b}},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape')hideTip()});
addEventListener('scroll',hideTip,{passive:true,capture:true});
function chooseBench(index){s.panel='Results';s.pa='';s.section=sections[index];s.track=firstTrack(index);s.models='all';s.size='all';s.page=1;openView('results')} // a type or class chosen on another bench need not exist here
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 const d=b.dataset;
 // a redraw replaces the pressed button: focus moves to its new copy (the selected bench tab, panel, experiment...), not
 // to the page (audit 30 Nov: Enter on a bench tab left focus on the body)
 const again=b.matches('[data-section],[data-panel],[data-cohort],[data-track],[data-bg-track],[data-layout],[data-sort],[data-page]')?[...b.attributes].filter(a=>a.name.startsWith('data-')&&a.name!=='data-anchor').map(a=>'['+a.name+'="'+CSS.escape(a.value)+'"]').join(''):'';
 if(again)setTimeout(()=>{if(!b.isConnected)document.querySelector(again)?.focus({preventScroll:true})});
 if(decClick(b))return;
 // the top bar's Results leads to the results also from Method and the other pages of a tab (Ümit's yes to #42069)
 if(d.view==='results'&&s.panel!=='Results'){s.panel='Results';s.pa='';s.track=trackBefore();s.page=1}
 if(d.view||d.goto)return openView(d.view||d.goto);
 if(d.panel){const left=s.panel==='Results'&&d.panel!=='Results',back=s.panel!=='Results'&&d.panel==='Results';if(left)leftTrack={section:s.section,snapshot:s.snapshot,track:s.track};s.panel=d.panel;s.pa=d.anchor||'';s.track=back?trackBefore():'';s.page=1;openView('results');return}
 if(d.newest){s.snapshot=dates[0];s.page=1;render();persist(true);return}
 if(d.incomplete){s.showIncomplete=!s.showIncomplete;s.page=1;render();return}
 if(d.others){s.showOthers=!s.showOthers;s.page=1;render();return}
 if(d.trackLink){s.track=d.trackLink;s.page=1;render();persist(true);return}
 if(has(d.section)){chooseBench(+d.section);return}
 if(d.ui){
  if(d.ui===s.ui)return;
  s.ui=d.ui==='tr'?'tr':'en';
  try{localStorage.setItem('hilde.language',s.ui)}catch{}
  render();persist(true);return
 }
 if(d.theme){chooseTheme(d.theme);return}
 if(d.cohort){s[d.cohort]=d.value;s.page=1;render();persist(true);return}
 if(d.track){s.track=d.track;s.page=1;render();persist(true);return}
 if(d.bgTrack){s.panel='Results';s.track=d.bgTrack;s.page=1;openView('results');return}
 if(d.act==='share'){persist();copy(location.href);return}
 if(d.act==='version'){persist();copy(versionURL());return}
 if(d.act==='filters'){filtersOpen=!filtersOpen;b.setAttribute('aria-expanded',filtersOpen);b.closest('.filterArea')?.classList.toggle('open',filtersOpen);return}
 if(d.clear){for(const k of d.clear==='all'?Object.keys(filterNames):[d.clear])s[k]='';s.page=1;render();persist(true);setTimeout(()=>($('.filterChips .chip')||$('#resultsHeading'))?.focus({preventScroll:true}));return}
 if(d.act==='reset'){const keep={ui:s.ui,ids:s.ids,snapshot:s.snapshot,section:s.section,view:s.view,panel:s.panel};Object.assign(s,blank(),keep);s.track=firstTrack(sections.indexOf(s.section));render();persist(true);return}
 if(d.act==='close'){closeModal();return}
 if(b.id==='sourcesBtn'){sourceDialog();return}
 if(d.detail){const r=records.get(d.detail);if(r)showDetail(r);return}
 if(d.toggleDetail){togglePick(d.toggleDetail);render();showDetail(records.get(d.toggleDetail),false);return}
 if(d.history){s.ids=uniq([...s.ids,d.origin,d.history]);openView('compare');return}
 if(d.remove){togglePick(d.remove);render();persist();return}
 if(d.sort!==undefined&&b.classList.contains('sortHead')){s.sort=d.sort;s.page=1;render();persist(true);return}
 if(d.layout){if(s.section==='Overall Intelligence'&&(d.layout==='resources'?s.sort==='mileage':['cost','latency'].includes(s.sort)))s.sort='';s.layout=d.layout;render();persist(true);return}
 if(d.page){s.page+=Number(d.page);render();persist(true);return}
 if(d.copy)copy(document.getElementById(d.copy).value)
});
document.addEventListener('change',e=>{
 const el=e.target;
 if(el.dataset.dec){decSet(el.dataset.dec,el.value);return}
 if('bench' in el.dataset){chooseBench(+el.value);$('#benchPick select')?.focus();return}
 if(el.dataset.historyPick){const r=records.get(el.dataset.historyPick);if(r&&el.value){historyPicked.set(r.id,el.value);historyLoad(r,el.value)}return}
 if(el.dataset.filter){s[el.dataset.filter]=el.value;s.page=1;render();persist(true)}
 if(el.dataset.pick){togglePick(el.dataset.pick);render();persist()}
});
document.addEventListener('input',e=>{
 const el=e.target;
 if(el.dataset.edit){edited.set(el.dataset.edit,el.value);const length=document.getElementById('len'+el.id);if(length)length.textContent=xLength(el.value)+' / 280'}
});
$('#modal').addEventListener('close',()=>{if(s.detail){s.detail='';persist()}});
$('#modal').addEventListener('click',e=>{if(e.target===$('#modal')){const q=e.target.getBoundingClientRect();if(e.clientX<q.left||e.clientX>q.right||e.clientY<q.top||e.clientY>q.bottom)closeModal()}});
window.addEventListener('popstate',()=>{const next=fromURL();if($('#modal').open)$('#modal').close();s=next;render();if(records.has(s.detail))showDetail(records.get(s.detail))});
// the centered title is the Atlas's home: Results of the first bench, newest snapshot, no filters (audit 30 Nov)
$('#atlasHome').addEventListener('click',e=>{if(e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();const ui=s.ui;closeModal();s=blank();s.ui=ui;render();persist(true)});
function applyLanguage(){
 document.documentElement.lang=s.ui;
 document.title='Model Atlas'; // the product name in both languages (Ümit #12533-#12538; audit 30 Nov)
 document.querySelectorAll('[data-ui]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.ui===s.ui));
 HildeI18n.localize(document.body,s.ui);
}
function chooseTheme(theme){
 document.documentElement.dataset.theme=theme;
 try{localStorage.setItem('hilde.atlas.theme',theme)}catch{}
 document.querySelectorAll('[data-theme-choice]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.theme===theme));
}
const loading=new Map();
function loadSnapshot(day){
 if(!loading.has(day))loading.set(day,(async()=>{const res=await fetch('data/'+day+'.json');if(!res.ok)throw Error(day);const json=await res.json();const views=await fetch('data/views/'+day+'.json');if(views.ok)guides.set(day,await views.json());sourceViews.set(day,json.sourceViews||{});commits.set(day,json.commit);{const seen=new Map();json.rows.forEach(r=>seen.set(r.id,(seen.get(r.id)||0)+1));json.rows.forEach(r=>{if(seen.get(r.id)>1)r.sharedId=true;records.set(r.id,languageRow(r))})}mileageTotals(json.rows);data.set(day,json.rows)})().catch(e=>{loading.delete(day);throw e})); // a failed load can be tried again
 return loading.get(day);
}
async function init(){
 chooseTheme(document.documentElement.dataset.theme||'light');
 document.querySelectorAll('i[data-icon]').forEach(i=>i.outerHTML=ic(i.dataset.icon));
 applyLanguage();
 try{
 const index=await (await fetch('data/index.json',{cache:'no-cache'})).json();
 dates.push(index.defaultSnapshot,...index.snapshots.map(x=>x.version).filter(v=>v!==index.defaultSnapshot));
 for(const x of index.snapshots)if(x.commit)commits.set(x.version,x.commit);
 for(const x of index.snapshots)if(x.v2)v2Snapshots.set(x.version,x.v2);
 s=fromURL(); // again, now that the snapshot list is known (a link's snapshot and picks are checked against it)
 // The shown snapshot (and those a shared link's picks name) first, the rest after the first render: each is ~4 MB.
 const wanted=uniq([s.snapshot,...[...s.ids,s.detail].filter(Boolean).map(id=>id.split(':')[0])].filter(v=>dates.includes(v)));
 await Promise.all(wanted.map(loadSnapshot));
 s.ids=s.ids.filter(id=>records.has(id)&&!textOnlyGraph(records.get(id)));if(!records.has(s.detail))s.detail='';render();persist();if(s.detail)showDetail(records.get(s.detail));
 // The others load only when wanted: a snapshot chosen in the list (render) or one a record's History opens.
 }catch{$('#workspace').innerHTML='<div class="panel empty"><strong>Source snapshots could not be loaded.</strong><p>Check your connection and try again.</p><button class="outline" id="retry">Reload</button></div>';HildeI18n.localize($('#workspace'),s.ui);$('#retry').onclick=()=>location.reload()}
}
init();
// the size-class strip loses its edge fade once scrolled to its end (codex #16245)
document.addEventListener('scroll',e=>{const t=e.target;if(t instanceof Element&&t.matches('.cohorts .cohortTabs,.panelTools .trackTabs.inline,.sectionTabs'))t.classList.toggle('atEnd',t.scrollLeft+t.clientWidth>=t.scrollWidth-2)},true);

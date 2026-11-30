
(() => {
  'use strict';
  const buttons=[...document.querySelectorAll('[data-theme-choice]')];
  const setTheme=theme=>{document.documentElement.dataset.theme=theme;for(const b of buttons)b.setAttribute('aria-pressed',String(b.dataset.themeChoice===theme));};
  for(const button of buttons)button.addEventListener('click',()=>{const theme=button.dataset.themeChoice;setTheme(theme);try{localStorage.setItem('toolbench-theme',theme);}catch(_){}});
  try{const theme=localStorage.getItem('toolbench-theme');if(theme==='dark'||theme==='light')setTheme(theme);}catch(_){}
  // Experiments (Ümit #12054/#12107; #19853/#19865): the Experiment menu shows one table at a time: each option names a
  // pane (a top-level section, or a part of the Tool choice section marked data-exp); '#tasks' shows the task description.
  // Every explanation sits in Method: a hash that points inside #method opens it and keeps the shown pane. Each history
  // entry remembers its pane (history.state.tbView), so Back and Forward restore it. Without JavaScript everything shows.
  const menu=document.getElementById('tb-experiment');
  const method=document.getElementById('method');
  const results=[...document.querySelectorAll('header a')].find(a=>(a.getAttribute('href')||'').startsWith('./'));
  const panes={};
  for(const o of (menu?[...menu.options]:[])){const id=o.value.slice(1);
    panes[id]=document.querySelector(`[data-exp="${id}"]`)||document.getElementById(id);}
  const tasks=document.getElementById('tasks');if(tasks)panes.tasks=tasks;
  const first=menu&&menu.options.length?menu.options[0].value.slice(1):null;
  const withFirst=[...document.querySelectorAll('#ours-what, .tb-notice')];  // shown with our bench's main table only
  const toolChoice=document.getElementById('tool-choice');
  const target=hash=>hash.length>1?document.getElementById(decodeURIComponent(hash.slice(1))):null;
  const inMethod=hash=>{const el=target(hash);return !!(method&&el&&method.contains(el));};
  const paneOf=hash=>{const id=decodeURIComponent(hash.slice(1));if(panes[id])return id;
    const el=target(hash);if(!el||inMethod(hash))return null;for(const [k,p] of Object.entries(panes))if(p&&p.contains(el))return k;return null;};
  let current=first;
  const remembered=()=>history.state&&panes[history.state.tbView]?history.state.tbView:null;
  const render=()=>{
    if(!first||Object.keys(panes).length<2)return;
    for(const [k,p] of Object.entries(panes))if(p)p.hidden=k!==current;
    if(toolChoice)toolChoice.hidden=!(panes[current]&&toolChoice.contains(panes[current]));
    for(const el of withFirst)el.hidden=current!==first;
    if(results){if(current!=='tasks')results.setAttribute('aria-current','page');else results.removeAttribute('aria-current');}
    if(menu&&current!=='tasks')menu.value='#'+current;
    if(menu)menu.closest('p').hidden=current==='tasks';
  };
  const remember=()=>history.replaceState({...(history.state||{}),tbView:current},'',location.href);
  const route=fromHistory=>{
    const saved=remembered(),own=paneOf(location.hash);
    if(fromHistory&&saved)current=saved;
    else if(own)current=own;
    else if(!inMethod(location.hash))current=first;
    render();remember();
    if(inMethod(location.hash)){method.open=true;target(location.hash).scrollIntoView();}
    else if(own&&own!==first&&!fromHistory)panes[own].scrollIntoView();
  };
  if(menu)menu.addEventListener('change',()=>{location.hash=menu.value;});
  if(results&&first)results.addEventListener('click',e=>{if(current!==first){e.preventDefault();current=first;
    history.pushState({tbView:first},'',results.getAttribute('href'));render();window.scrollTo(0,0);}});
  for(const link of document.querySelectorAll('a[href^="#"]'))link.addEventListener('click',()=>{if(inMethod(link.getAttribute('href')))method.open=true;});
  window.addEventListener('hashchange',()=>route(false));window.addEventListener('popstate',()=>route(true));
  current=remembered()||paneOf(location.hash)||first;route(false);
})();

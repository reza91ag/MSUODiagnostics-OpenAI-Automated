'use strict';
const $=id=>document.getElementById(id);
let csrf=null,catalog=null,current=null,mode='visual',changes={},nodes=[],sourceDoc=null,originalText=[],dirty=false,busy=false;
const status=(text,type='')=>{$('status').className='status '+type;$('status').textContent=text};
async function api(path,body){let opts={credentials:'same-origin'};if(body!==undefined){opts.method='POST';opts.headers={'Content-Type':'application/json','X-CSRF-Token':csrf||''};opts.body=JSON.stringify(body)}let r=await fetch(path,opts),data=await r.json();if(!r.ok)throw Error(data.error||'Request failed');return data}
function loginUI(){ $('login').hidden=false;$('workspace').hidden=true;$('logout').hidden=true }
function signedIn(){ $('login').hidden=true;$('workspace').hidden=false;$('logout').hidden=false }
function setDirty(value){dirty=value;$('publish').disabled=!dirty||busy}
function button(item){let b=document.createElement('button');b.dataset.key=item.key;if(item.page){let n=document.createElement('span');n.textContent=String(item.page).padStart(2,'0');b.append(n)}b.append(document.createTextNode(item.title));b.addEventListener('click',()=>open(item.key));return b}
function nav(){ $('siteNav').replaceChildren(...catalog.site.map(button));let q=$('filter').value.toLowerCase();$('docsNav').replaceChildren(...catalog.reference.filter(x=>x.title.toLowerCase().includes(q)||String(x.page).includes(q)).map(button));document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.key===current?.key))}
async function loadCatalog(){catalog=await api('/api/catalog');nav()}
function editableTextNodes(doc){let walker=doc.createTreeWalker(doc.body,NodeFilter.SHOW_TEXT);let found=[];while(walker.nextNode()){let t=walker.currentNode,p=t.parentElement;if(!t.nodeValue.trim()||!p||p.closest('script,style,noscript,svg,template,code,pre,textarea,select,option'))continue;if(t.nodeValue.trim().length<2)continue;found.push(t)}return found}
function buildNodes(source){sourceDoc=new DOMParser().parseFromString(source,'text/html');nodes=editableTextNodes(sourceDoc);originalText=nodes.map(n=>n.nodeValue)}
function buildFields(targetIndex){let query=$('textFilter').value.toLowerCase(),list=current.spans||originalText,fragment=document.createDocumentFragment(),count=0;list.forEach((v,i)=>{let value=changes[i]??v;if(query&&!String(value).toLowerCase().includes(query))return;if(++count>300&&i!==targetIndex)return;let row=document.createElement('div');row.className='field'+(i in changes?' modified':'');let l=document.createElement('label');l.textContent=(current.page?'Line ':'Text ')+(i+1);let field=document.createElement('textarea');field.rows=Math.min(5,Math.max(2,Math.ceil(value.length/65)));field.value=value;field.dataset.editIndex=String(i);field.spellcheck=false;field.addEventListener('input',()=>{let x=field.value;if(current.page)x=x.replace(/[\r\n]/g,' ');if(x===v)delete changes[i];else changes[i]=x;row.classList.toggle('modified',i in changes);setDirty(Object.keys(changes).length>0);schedulePreview()});row.append(l,field);fragment.append(row)});$('fields').replaceChildren(fragment);if(count>300){let p=document.createElement('p');p.className='muted';p.textContent='Showing first 300 matches. Use the search field to find other text.';$('fields').append(p)}}
function visualSource(){if(current.page){let index=0;return current.source.replace(/(<span style="left:[^"]+">)([\s\S]*?)(<\/span>)/g,(m,a,b,c)=>{let i=index++;if(!(i in changes))return m;let div=document.createElement('div');div.textContent=changes[i];return a+div.innerHTML+c})}if(!Object.keys(changes).length)return current.source;nodes.forEach((n,i)=>n.nodeValue=changes[i]??originalText[i]);return '<!doctype html>\n'+sourceDoc.documentElement.outerHTML}
function effectiveSource(){return mode==='source'?$('source').value:visualSource()}
function preview(){if(!current)return;let doc=new DOMParser().parseFromString(effectiveSource(),'text/html');doc.querySelectorAll('script,iframe,object,embed,base,meta[http-equiv]').forEach(x=>x.remove());doc.querySelectorAll('*').forEach(el=>{for(let a of [...el.attributes]){if(a.name.startsWith('on'))el.removeAttribute(a.name);if(['href','src','poster'].includes(a.name)){try{let url=new URL(a.value,current.url);if(['https:','data:'].includes(url.protocol))el.setAttribute(a.name,url.href);else el.removeAttribute(a.name)}catch{el.removeAttribute(a.name)}}}if(el.tagName==='A')el.removeAttribute('href')});doc.querySelectorAll('input,button,select,textarea').forEach(el=>el.disabled=true);let s=doc.createElement('style');s.textContent=current.page?'body{background:#525659!important}.top,.toolbar,aside,.bottom{display:none!important}.workspace{display:block!important}.viewport{padding:12px!important}.paper{zoom:.72!important;margin:auto!important}':'html{scroll-behavior:auto!important}';doc.head.append(s);$('preview').srcdoc='<!doctype html>'+doc.documentElement.outerHTML}
let timer;function schedulePreview(){clearTimeout(timer);timer=setTimeout(preview,350)}
async function open(key,force=false){if(busy)return false;if(dirty&&!force&&!window.confirm('Discard unpublished edits?'))return false;busy=true;$('publish').disabled=true;status('Loading latest revision…');try{current=await api('/api/page?key='+encodeURIComponent(key));changes={};dirty=false;mode='visual';originalText=[];nodes=[];if(!current.page)buildNodes(current.source);$('category').textContent=current.page?'API REFERENCE · PAGE '+current.page:'PUBLIC WEBSITE';$('pageTitle').textContent=current.title;$('pageUrl').replaceChildren();let a=document.createElement('a');a.href=current.url;a.target='_blank';a.rel='noopener';a.textContent=current.url;$('pageUrl').append(a);$('sourceMode').hidden=Boolean(current.page);$('source').hidden=true;$('fields').hidden=false;$('textFilter').hidden=false;$('textFilter').value='';$('visualMode').classList.add('active');$('sourceMode').classList.remove('active');$('help').textContent=current.page?'Edit existing lines without shifting the original page layout. Publication regenerates this PDF sheet and updates the HTML reference together. Longer text may be rejected to preserve fit.':'Edit the visible text or switch to HTML for full layout and code changes. Preview disables website scripts and form actions.';$('empty').hidden=true;$('editGrid').hidden=false;$('reload').disabled=false;buildFields();preview();nav();status('Loaded revision '+current.head.slice(0,8));return true;}catch(e){status(e.message,'error');return false}finally{busy=false;setDirty(dirty)}}
$('filter').addEventListener('input',()=>catalog&&nav());$('textFilter').addEventListener('input',buildFields);$('refreshPreview').addEventListener('click',preview);
$('reload').addEventListener('click',()=>current&&open(current.key));
$('sourceMode').addEventListener('click',()=>{if(mode==='source'||current.page)return;$('source').value=visualSource();mode='source';$('source').hidden=false;$('fields').hidden=true;$('textFilter').hidden=true;$('visualMode').classList.remove('active');$('sourceMode').classList.add('active')});
$('visualMode').addEventListener('click',()=>{if(mode==='visual')return;if($('source').value!==current.source&&!window.confirm('Switching to text mode discards raw HTML edits. Continue?'))return;mode='visual';changes={};buildNodes(current.source);$('source').hidden=true;$('fields').hidden=false;$('textFilter').hidden=false;$('visualMode').classList.add('active');$('sourceMode').classList.remove('active');buildFields();setDirty(false);preview()});
$('source').addEventListener('input',()=>{setDirty($('source').value!==current.source);schedulePreview()});
$('loginForm').addEventListener('submit',async e=>{e.preventDefault();let token=$('token').value;$('token').value='';let submit=e.target.querySelector('button');submit.disabled=true;$('loginStatus').textContent='Checking GitHub access…';$('loginStatus').className='';try{let result=await api('/api/login',{token});csrf=result.csrf;signedIn();await loadCatalog()}catch(err){$('loginStatus').textContent=err.message;$('loginStatus').className='error';loginUI()}finally{token='';submit.disabled=false}});
$('logout').addEventListener('click',async()=>{if(dirty&&!window.confirm('Discard unpublished edits and sign out?'))return;try{await api('/api/logout',{})}catch{}csrf=null;current=null;changes={};clearSearchIndex();setDirty(false);$('preview').srcdoc='';loginUI()});
$('publish').addEventListener('click',()=>{if(!current||!dirty)return;$('confirmText').textContent=current.page?'Publish '+current.title+' to GitHub? The corresponding PDF page will be regenerated; all other PDF pages remain unchanged.':'Publish '+current.title+' to the main branch? This triggers the existing deployment workflow.';$('confirm').showModal()});
$('cancel').addEventListener('click',()=>$('confirm').close());$('confirmPublish').addEventListener('click',async()=>{$('confirm').close();busy=true;setDirty(true);status('Publishing: verifying revision and generating artifacts…');try{let result=await api('/api/publish',current.page?{key:current.key,head:current.head,changes}:{key:current.key,head:current.head,source:effectiveSource()});clearSearchIndex();setDirty(false);busy=false;await open(current.key,true);$('status').replaceChildren(document.createTextNode('Committed '+result.commit.slice(0,8)+'. Deployment is handled by GitHub Actions. '));let a=document.createElement('a');a.href=result.github;a.target='_blank';a.rel='noopener';a.textContent='View commit ↗';$('status').append(a);$('status').className='status success'}catch(e){status(e.message,'error');busy=false;setDirty(true)}});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
(async()=>{try{let session=await api('/api/session');if(session.signedIn){csrf=session.csrf;signedIn();await loadCatalog()}else loginUI()}catch{loginUI()}})();


// Global search: the index is obtained through the authenticated editor API.
let searchPages=null,searchLoading=null,searchGeneration=0,searchLimit=100,searchSelecting=false;
const normalized=s=>String(s??'').replace(/\s+/g,' ').trim();
const folded=s=>normalized(s).toLowerCase();
function clearSearchIndex(){searchGeneration++;searchPages=null;searchLoading=null;$('refreshIndex').disabled=false;$('globalResults').replaceChildren();$('globalQuery').value=''}
function entriesFor(p){
 if(p.key===current?.key&&mode==='visual'){
  return (current.spans||originalText).map((v,i)=>changes[i]??v);
 }
 return p.entries;
}
function findMatches(p,query){
 const q=folded(query),values=entriesFor(p),matches=[];
 if(!q||!values)return matches;
 for(let i=0;i<values.length;i++){
  const value=String(values[i]),f=folded(value);
  let score=f.includes(q)?(f===q?4:3):0,excerpt=normalized(value);
  // A phrase may span adjacent editable lines or text nodes.
  if(!score&&f&&q.includes(' ')){
   let combined=f,display=excerpt;
   for(let j=i+1;j<Math.min(values.length,i+5)&&combined.length<q.length+f.length+200;j++){
    const next=normalized(values[j]);combined+=' '+next.toLowerCase();display+=' '+next;
    const at=combined.indexOf(q);
    if(at>=0&&at<f.length&&at+q.length>f.length){score=2;excerpt=display;break}
   }
  }
  if(score)matches.push({page:p,index:i,value,excerpt,score});
 }
 return matches;
}
function highlight(el,value,query){
 const q=folded(query),lower=value.toLowerCase(),at=q?lower.indexOf(q):-1;
 if(at<0){el.textContent=value;return}
 el.append(document.createTextNode(value.slice(0,at)));
 const mark=document.createElement('mark');mark.textContent=value.slice(at,at+q.length);el.append(mark,document.createTextNode(value.slice(at+q.length)));
}
function renderGlobalSearch(){
 const output=$('globalResults'),q=normalized($('globalQuery').value);output.replaceChildren();
 if(searchLoading){$('searchStatus').textContent='Loading editable content from GitHub…';return}
 if(!searchPages){$('searchStatus').textContent='Load the latest content with Refresh.';return}
 const failed=searchPages.filter(p=>p.unavailable).length;
 const warning=failed?' · '+failed+' pages unavailable; refresh to retry.':'';
 if(!q){$('searchStatus').textContent='Ready to search '+(searchPages.length-failed)+' pages'+warning;return}
 const matches=searchPages.filter(p=>!p.unavailable).flatMap(p=>findMatches(p,q)).sort((a,b)=>b.score-a.score||(a.page.page??0)-(b.page.page??0)||a.index-b.index);
 $('searchStatus').textContent=matches.length+' matching editable '+(matches.length===1?'passage':'passages')+' on '+new Set(matches.map(m=>m.page.key)).size+' pages'+warning;
 for(const match of matches.slice(0,searchLimit)){
  const b=document.createElement('button');b.type='button';b.className='global-result';
  const heading=document.createElement('strong');heading.textContent=match.page.title;
  const meta=document.createElement('span');meta.className='result-meta';meta.textContent=(match.page.page?'Page '+match.page.page+' · Line ':'Website · Text ')+(match.index+1);
  const passage=document.createElement('span');passage.className='result-passage';
  const at=folded(match.excerpt).indexOf(folded(q)),start=Math.max(0,at-70),end=Math.min(match.excerpt.length,Math.max(240,at+q.length+100));
  highlight(passage,(start?'…':'')+match.excerpt.slice(start,end)+(end<match.excerpt.length?'…':''),q);
  b.append(heading,meta,passage);b.addEventListener('click',()=>selectSearchResult(match,q));output.append(b);
 }
 if(matches.length>searchLimit){const more=document.createElement('button');more.type='button';more.textContent='Show more results';more.addEventListener('click',()=>{searchLimit+=100;renderGlobalSearch()});output.append(more)}
}
async function loadSearchIndex(force=false){
 if(searchLoading)return searchLoading;
 if(searchPages&&!force){renderGlobalSearch();return}
 const generation=searchGeneration;
 searchLoading=(async()=>{try{
  const result=await api('/api/search-index');
  if(searchGeneration!==generation)return;
  searchPages=result.pages.map(p=>({...p,entries:p.unavailable?[]:p.spans||editableTextNodes(new DOMParser().parseFromString(p.source,'text/html')).map(n=>n.nodeValue)}));
 }catch(e){if(searchGeneration===generation){searchPages=null;$('searchStatus').textContent=e.message+' — use Refresh to retry.'}}
 finally{if(searchGeneration===generation){searchLoading=null;$('refreshIndex').disabled=false;if(searchPages)renderGlobalSearch()}}})();
 $('refreshIndex').disabled=true;renderGlobalSearch();return searchLoading;
}
async function selectSearchResult(match,query){
 if(searchSelecting||busy)return;
 searchSelecting=true;
 try{
  if(current?.key!==match.page.key||mode!=='visual'){
   if(!await open(match.page.key))return;
  }
  const values=(current.spans||originalText).map((v,i)=>changes[i]??v);
  let index=match.index;
  // Never jump to a stale line number after another editor changed the document.
  if(values[index]!==match.value){
   const exact=values.indexOf(match.value);
   if(exact>=0)index=exact;
   else{
    const candidates=findMatches({...match.page,entries:values},query);
    if(!candidates.length){$('searchStatus').textContent='This passage changed. Refresh the search index and try again.';return}
    index=candidates[0].index;
   }
  }
  $('textFilter').value='';buildFields(index);
  const field=$('fields').querySelector('textarea[data-edit-index="'+index+'"]');
  if(!field){$('searchStatus').textContent='Could not locate the editable field.';return}
  $('searchDialog').close();field.scrollIntoView({block:'center'});field.focus({preventScroll:true});
  const at=field.value.toLowerCase().indexOf(query.toLowerCase());
  if(at>=0)field.setSelectionRange(at,at+query.length);else field.setSelectionRange(0,field.value.length);
 }finally{searchSelecting=false}
}
function showGlobalSearch(){
 if(!catalog||$('workspace').hidden||$('searchDialog').open)return;
 $('searchDialog').showModal();$('globalQuery').focus();loadSearchIndex();
}
$('globalSearch').addEventListener('click',showGlobalSearch);
$('closeSearch').addEventListener('click',()=>$('searchDialog').close());
$('refreshIndex').addEventListener('click',()=>loadSearchIndex(true));
$('globalQuery').addEventListener('input',()=>{searchLimit=100;renderGlobalSearch()});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!$('workspace').hidden){e.preventDefault();showGlobalSearch()}});

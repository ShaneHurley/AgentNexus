// Render only local data. Never execute Markdown HTML, load remote images, or embed remote fonts.
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import MarkdownIt from 'markdown-it';
import {renderMermaidSVG} from 'beautiful-mermaid';
const base=process.argv[2];
const read=name=>readFileSync(join(base,name),'utf8');
const meta=JSON.parse(read('review.json'));
const md=new MarkdownIt({html:false,linkify:false}).disable(['image','link','autolink']);
const esc=md.utils.escapeHtml;
const comment=read('comment.txt').trim();
const chart=read('flow.mmd').trim();
// Keep the full file hash in Markdown and in the expandable provenance footer.
const guide=read('guide.md').replace(/^(Source: .*?) \| File SHA-256: `([0-9a-f]{64})`$/gm,
    (line,source,hash)=>hash===meta.sha256?source:line);
let diagram='';
if(chart){
  // Mermaid entities in source labels must be decoded exactly once for this renderer.
  const labels=chart.replace(/#(lt|gt|amp|quot|[0-9]+);/g,(_,name)=>
      ({lt:'<',gt:'>',amp:'&',quot:'”'}[name] || String.fromCodePoint(Number(name))));
  const svg=renderMermaidSVG(labels,{bg:'#f5f6f0',fg:'#183741',accent:'#08705f',line:'#537478',font:'system-ui'})
      .replace(/@import.*$/gm, '').replace(/[ \t]+$/gm, '');
  if(/<script|<foreignObject|onload=|<image|@import/i.test(svg))throw Error('Unsafe diagram');
  writeFileSync(join(base,'flow.svg'),svg);
  const label=/\.py[iw]?$/i.test(meta.path || meta.source.split(':')[0]) ? 'Control flow' : 'Source location';
  diagram='<aside><div>'+label+' <a href="flow.svg">Full size ↗</a></div><a href="flow.svg" aria-label="Open the full-size diagram"><img alt="'+label+' for the cited section" src="flow.svg"></a></aside>';
}
writeFileSync(join(base,'index.html'),'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+
'<meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; img-src &apos;self&apos; file:; style-src &apos;unsafe-inline&apos;">'+
'<title>'+esc(meta.source)+'</title><style>'+
'body{color:#183741;background:#fffefa;font:17px/1.64 system-ui;margin:3% auto;width:91%;max-width:1190px}header,footer,aside div{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:#086256}aside div{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}a{color:#086256;text-underline-offset:3px}a:hover,a:focus-visible{color:#173640}aside img{cursor:zoom-in}article{min-width:0}blockquote{margin:1em 0;padding:1px 18px;border-left:3px solid #548878;color:#31574e}li+li{margin-top:8px}header,footer{padding:16px 0;border-bottom:1px solid #aac1bb;display:flex;justify-content:space-between;gap:1em;flex-wrap:wrap}main{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr);gap:4%;padding:38px 0}article,footer,header{overflow-wrap:anywhere}h1,h2,h3{line-height:1.18}h1,h2{font-family:Georgia,serif;font-weight:400}h1{font-size:clamp(33px,4.6vw,53px);letter-spacing:-.04em;margin:0 0 26px}h2{font-size:29px}code{font: .88em/1.55 ui-monospace,monospace;background:#e5efe8;padding:.12em .25em}pre{white-space:pre-wrap;padding:16px;background:#163541;color:white;border-radius:6px}pre code{font-size:.8em;background:none;padding:0}summary{cursor:pointer}details code{display:block;max-width:100%;letter-spacing:0}aside{padding:22px;border-radius:12px;background:#f5f6f0;align-self:start}img{display:block;max-height:890px;width:100%;object-fit:contain;margin:22px auto 0}footer{border-top:1px solid #aac1bb;border-bottom:0;text-transform:none}table{display:block;overflow:auto}td,th{padding:5px;border-bottom:1px solid #aac1bb} @media(max-width:760px){main{display:block}aside{margin-top:26px}} @media print{aside,pre{break-inside:avoid}*{print-color-adjust:exact}}'+
'</style><header><span>Technical guide &nbsp; / &nbsp; '+esc(meta.audience)+'</span><span>Draft · '+(meta.writer==='offline'?'offline · myVoice prompt ':'myVoice ')+esc(meta.myVoice)+'</span></header><main><article>'+
md.render(guide)+(comment?'<h2>Suggested code comment</h2><pre><code>'+esc(comment)+'</code></pre>':'')+'</article>'+diagram+'</main><footer><a href="guide.md">Markdown</a><span>'+esc(meta.source)+'</span><details><summary>'+esc(meta.writer)+' · File SHA-256 '+esc(meta.sha256.slice(0,12))+'</summary><code>'+esc(meta.sha256)+'</code></details></footer>');

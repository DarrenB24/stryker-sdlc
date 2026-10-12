import React from 'react';
import {ExternalLink,PlugZap,RotateCcw} from 'lucide-react';
import {api} from '../../api';
import {useStore} from '../store';
import {Button,Card,Chip,Empty,PageHead,when} from '../ui';

export function SettingsPage(){
  const {health,project,ctx,prefix,run,pending,aiReady}=useStore();
  const failed=ctx.jobs.filter(j=>j.status==='failed'||j.status==='interrupted');
  const rows:[string,React.ReactNode][]=health?[
    ['AI for questions and the spec',<>{aiReady?<Chip tone="done">{health.ai_provider}</Chip>:<Chip tone="bad">Not connected</Chip>} <span className="muted small">{health.text_model}</span></>],
    ['Background worker',health.worker_running?<Chip tone="done">Running</Chip>:<Chip tone="bad">Stopped: restart the app</Chip>],
    ['Voice transcription',health.transcription_configured?<Chip tone="done">Azure</Chip>:<Chip>Not configured</Chip>],
    ['Word and PDF export',health.pdf_ready?<Chip tone="done">LibreOffice found</Chip>:<Chip>JSON only (install LibreOffice)</Chip>]]:[];
  return <main className="page">
    <PageHead eyebrow="Workspace" title="Settings and activity" lede="Connections, the background worker, and any job that needs a retry."/>
    <div className="grid two">
      <Card title="Connections">
        <div className="list">{rows.map(([k,v])=><div className="list-row" key={k} style={{gridTemplateColumns:'1fr auto'}}><span>{k}</span><span>{v}</span></div>)}</div>
        {health?.configuration_error&&<p className="small" style={{color:'var(--danger)'}}>{health.configuration_error}</p>}
        {project&&<div className="actions"><Button icon={<PlugZap size={15}/>} disabled={!aiReady} loading={pending('validate')} onClick={()=>run('validate',()=>api(prefix+'/validate-azure','POST',{}),'Sent one short test request. The result appears under jobs.')}>Test the AI connection</Button></div>}
      </Card>
      <Card title="Configure AI" subtitle="Set in .env at the repository root, then restart the app.">
        <p className="small"><b>Claude Code (no Azure keys):</b> <code>SDLC_AI_BACKEND=claude-cli</code> runs questioning, the analysts and the assistant through your Claude login. <code>SDLC_FACTORY_BACKEND=claude-cli</code> does the same for the Code Factory.</p>
        <p className="small"><b>Azure OpenAI:</b> set <code>AZURE_OPENAI_ENDPOINT</code>, <code>AZURE_OPENAI_API_KEY</code> and <code>AZURE_OPENAI_GPT_MODEL</code>.</p>
        <p className="small muted">Word round-trip editing, dictation and the document-style editors are in the <a href="/classic.html">classic interface <ExternalLink size={11}/></a>.</p>
      </Card>
    </div>
    {project&&<Card title="Jobs that need a retry" subtitle={`For ${project.system_name}. A failed request keeps your earlier content.`}>
      {!failed.length?<Empty title="Nothing failed"/>:<div className="list">{failed.map(j=><div className="list-row" key={j.id}><span className="dot bad"/>
        <div><div className="title">{j.kind.replace(/_/g,' ')}</div><div className="detail">{j.error||j.progress} · {when(j.created_at)}</div></div>
        <Button size="sm" icon={<RotateCcw size={13}/>} loading={pending('retry:'+j.id)} onClick={()=>run('retry:'+j.id,()=>api(prefix+'/jobs/'+j.id+'/retry','POST',{}),'Retry queued.')}>Retry</Button></div>)}</div>}
    </Card>}
  </main>;
}

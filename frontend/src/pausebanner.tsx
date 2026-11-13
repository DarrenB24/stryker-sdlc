// Why the Code Factory's agents are waiting rather than working (after DarrenB24/stryker_sdlc2's Factory page): the
// Claude plan's usage limit, or an expired login. The scheduler records it while it waits (factory/scheduler.py)
// and resumes on its own; without this the tasks just kept saying "Working…".
import {Clock,LogIn} from 'lucide-react';

export function PauseBanner({paused}:{paused:{reason:string;until:string}}){
 const until=paused.until?new Date(paused.until):null,at=until&&!isNaN(until.getTime())?until.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}):'';
 return paused.reason==='auth'
  ?<div className="pause-banner auth" role="status"><LogIn size={16}/><div><strong>Paused: the Claude login expired</strong><span>Sign in again (run <code>claude</code>, then <code>/login</code>). The build checks every 5 minutes and carries on by itself once the login works.</span></div></div>
  :<div className="pause-banner" role="status"><Clock size={16}/><div><strong>Paused: Claude usage limit reached</strong><span>{at?`The build resumes by itself at about ${at}. `:'The build resumes by itself when the limit resets. '}No attempts are counted while it waits.</span></div></div>;
}

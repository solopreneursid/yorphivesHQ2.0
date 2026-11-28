"""Bounded research planning and link discovery; candidates never grant network authority."""
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from .core import DomainError
from .research import Research, validate_url, MIN_INTERVAL, DAILY_FETCHES, automation_state
from .flow import now_seconds, bounded_int

class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a' and len(self.urls) < 32:
            self.urls.extend(v for k,v in attrs if k == 'href' and v and len(v) <= 2048 and len(self.urls)<32)

class Discovery:
    def __init__(self, store): self.store = store

    def plan(self):
        with self.store.transaction():
            self.store.verify()
            sources, runs = Research(self.store)._state()
            now = now_seconds()
            budget = max(0, DAILY_FETCHES-sum(r['started_at']>now-86400 for r in runs.values()))
            states=[]
            for sid, source in sources.items():
                history=[r for r in runs.values() if r['source_id']==sid]
                last=max((r['started_at'] for r in history),default=None)
                success=max((r['started_at'] for r in history if r.get('state') in ('collected','duplicate','unchanged')),default=None)
                states.append({'source_id':sid,'url':source['url'],'enabled':source['enabled'],'last_attempt':last,'last_success':success,
                    'due':source['enabled'] and (last is None or now-last>=MIN_INTERVAL),
                    'freshness':'unknown' if success is None else ('stale' if now-success>=86400 else 'recent'),
                    'credibility':'not_assessed'})
            states.sort(key=lambda s:(s['last_attempt'] is not None,s['last_attempt'] or 0,s['source_id']))
            candidates={}
            registered={s['url'] for s in sources.values()}
            for eid,e in self.store.state()[0].items():
                if e.get('origin')!='public_https_excerpt' or e.get('media_type')!='text/html': continue
                if not sources.get(e.get('source_id'),{}).get('enabled'): continue
                parser=Links(); parser.feed(e['observation'])
                for href in parser.urls:
                    try: url=validate_url(urljoin(e['source'],href))
                    except (DomainError,ValueError): continue
                    if url in registered or url in candidates or len(candidates)>=64: continue
                    candidates[url]={'url':url,'discovered_in':eid,'same_host':urlsplit(url).hostname==urlsplit(e['source']).hostname,'state':'owner_enrollment_required'}
            return {'sources':states,'candidates':list(candidates.values()),'remaining_attempts':budget,'automation':automation_state(self.store),'authority':'owner_enrolled_sources_only','corroboration_verified':False}

    def cycle(self, limit=2, *, automatic=False):
        """Bounded selection; original collector rechecks budgets and revocation."""
        bounded_int(limit,'cycle limit',1,4)
        plan=self.plan(); results=[]
        if automatic and not plan['automation']['enabled']: return {'results':[],'state':'automation_disabled','external_spend_paise':0}
        for source in [s for s in plan['sources'] if s['due']][:min(limit,plan['remaining_attempts'])]:
            try: result=Research(self.store).collect('yorpresearch-cycle',source['source_id'],automatic=automatic)
            except DomainError as exc: result={'state':'skipped','reason':str(exc)}
            results.append({'source_id':source['source_id'],**result})
        return {'results':results,'candidate_enrollment':'owner_only','external_spend_paise':0}

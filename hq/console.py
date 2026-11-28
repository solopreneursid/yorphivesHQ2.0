"""Authenticated loopback-only read-only console. Never expose on public HTTP."""
from base64 import b64decode
import binascii
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from .core import Store, canonical, DomainError
from .security import _owner, _matches, private_database
from .strategy import Strategy
from .finance import Finance
from .discovery import Discovery
from .lab import Lab
from .sentinel import health, evolution
from .evolution import Evolution
from .corroboration import Corroboration
from .accounting import Accounting
from .semantic import Semantic
from .effectiveness import effectiveness
from .coordination import plan as coordination_plan
from .operation import status as operation_status
from . import __version__


def snapshot(store):
    status = store.status()
    opportunities = Strategy(store).list()
    finance = Finance(store).list()
    return {'version': __version__, 'mode':'local_read_only', 'journal_events':status['events'],
            'evidence_count':status['evidence_count'], 'accepted_evidence_count':status['accepted_evidence_count'],
            'recommendation_count':status['recommendation_count'],
            'external_budget_inr_paise':status['policy']['external_budget_inr_paise'],
            'operation':operation_status(store), 'semantic_drafts':Semantic(store).list(), 'effectiveness':effectiveness(store), 'cash_ledger': Accounting(store).list(), 'claims': Corroboration(store).list(), 'update_candidates': Evolution(store).list(), 'coordination': coordination_plan(store), 'research': Discovery(store).plan(), 'experiments':Lab(store).list(), 'health':health(store), 'evolution':evolution(store),
            'financial_projections':[{'id':p['projection_id'],'title':p['title'],'state':p['state'],'gaps':p['gaps'],'base_monthly_operating_result_paise':p['scenarios']['base']['projection']['monthly_operating_result_paise'],'base_peak_funding_gap_paise':p['scenarios']['base']['projection']['peak_funding_gap_paise']} for p in finance],
            'opportunities':[{'id':p['opportunity_id'],'title':p['title'],'state':p['state'],'gaps':p['gaps']} for p in opportunities]}


def render(data):
    e = lambda v: escape(str(v), quote=True)
    cards = ''.join(f'<article><h2>{e(label)}</h2><strong>{e(data[key])}</strong></article>' for label,key in [('Journal events','journal_events'),('Evidence records','evidence_count'),('Accepted evidence','accepted_evidence_count'),('Recommendations','recommendation_count')])
    rows = ''.join(f'<tr><td>{e(p["title"])}</td><td>{e(p["state"])}</td><td>{e("; ".join(p["gaps"]) or "No recorded gaps")}</td></tr>' for p in data['opportunities']) or '<tr><td colspan="3">No opportunities registered. No simulated records.</td></tr>'
    financial = ''.join(f'<tr><td>{e(p["title"])}</td><td>{e(p["state"])}</td><td>{e(p["base_monthly_operating_result_paise"])}</td><td>{e(p["base_peak_funding_gap_paise"])}</td><td>{len(p["gaps"])}</td></tr>' for p in data['financial_projections']) or '<tr><td colspan="5">No financial projections registered.</td></tr>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>YorpHives HQ 2.0</title><style>body{{margin:0;background:#101923;color:#eef3f8;font:16px/1.6 system-ui}}main{{max-width:1050px;margin:auto;padding:32px 20px}}small,p{{color:#b4c5d6}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px}}article,table{{background:#182737;border:1px solid #34465b;border-radius:10px;padding:16px}}h2{{font-size:16px}}strong{{font-size:28px;color:#7edbc4}}table{{width:100%;border-collapse:collapse}}th,td{{padding:12px;text-align:left;border-bottom:1px solid #34465b;overflow-wrap:anywhere}}.scroll{{overflow:auto}}a{{color:#7edbc4}}</style></head><body><main><small>LOCAL · AUTHENTICATED · READ ONLY · v{e(data['version'])}</small><h1>YorpHives HQ 2.0</h1><p>Actual local database snapshot. Refresh to obtain current records. Strategic review candidates are not validated investments or execution authorizations.</p><div class="grid">{cards}</div><h2>Strategic opportunities</h2><div class="scroll"><table><thead><tr><th>Hypothesis</th><th>State</th><th>Evidence gaps</th></tr></thead><tbody>{rows}</tbody></table></div><h2>Financial projections · INR paise</h2><p>Scenario estimates, not actual revenue or spending authorization.</p><div class="scroll"><table><thead><tr><th>Projection</th><th>State</th><th>Monthly result (base)</th><th>Funding gap (base)</th><th>Evidence gaps</th></tr></thead><tbody>{financial}</tbody></table></div><h2>Research, experiments and reliability</h2><p>Registered sources: {len(data['research']['sources'])} · Discovered candidates: {len(data['research']['candidates'])} · Experiments: {len(data['experiments'])}</p><p>Health alerts: {e(', '.join(data['health']['alerts']) or 'No alerts in this local check')} · Evolution review candidates: {len(data['evolution']['candidates'])}</p><p>Intelligence review actions: {len(data['coordination']['actions'])} · <a href="/api/status">See action records</a>. No semantic corroboration is claimed.</p><p>Cash ledger entries: {len(data['cash_ledger']['entries'])}. Not bank-reconciled accounts. <a href="/api/status">Recorded cash flows</a>.</p><p>Claim-level corroboration records: {len(data['claims'])}. Publisher independence is not automatically verified.</p><p>Update qualification candidates: {len(data['update_candidates'])} · <a href="/api/status">Validation records</a>. No automatic release authority.</p><p>Autonomous semantic cycle: {e('enabled' if data['operation']['enabled'] else 'disabled')} · Daily reservations: {data['operation']['daily_reservations']}/{data['operation']['daily_limit']}. <a href="/api/status">Operation status</a>.</p><p>Semantic draft hypotheses: {len(data['semantic_drafts'])} · Current reviewed experiment outcomes: {data['effectiveness']['current_reviewed_outcomes']}. No verified commercial success is claimed.</p><p>Authorized external budget: {e(data['external_budget_inr_paise'])} paise. <a href="/api/status">JSON snapshot</a></p></main></body></html>'''


def make_server(path, port=8765):
    if type(port) is not int or not 0 <= port <= 65535:
        raise DomainError('invalid console port')
    private_database(path)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def setup(self):
            super().setup()
            self.connection.settimeout(3)
        def reply(self, code, body, mime='text/plain; charset=utf-8', challenge=False):
            data = body.encode('utf-8')
            self.send_response(code)
            for key,value in {'Content-Type':mime,'Content-Length':str(len(data)), 'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",'Cross-Origin-Resource-Policy':'same-origin'}.items():
                self.send_header(key,value)
            if challenge: self.send_header('WWW-Authenticate','Basic realm="YorpHives local owner", charset="UTF-8"')
            self.end_headers()
            if self.command != 'HEAD': self.wfile.write(data)
        def do_GET(self):
            if self.headers.get_all('Host') != [f'127.0.0.1:{self.server.server_port}'] or self.headers.get('Sec-Fetch-Site') not in (None,'none','same-origin') or self.headers.get('Origin') is not None:
                return self.reply(403,'Local origin required')
            if self.path not in ('/','/api/status'):
                return self.reply(404,'Not found')
            auth = self.headers.get_all('Authorization') or []
            try:
                if len(auth)!=1 or not auth[0].startswith('Basic ') or len(auth[0])>512: raise ValueError()
                username, token = b64decode(auth[0][6:],validate=True).decode('utf-8').split(':',1)
                if username != 'owner': raise ValueError()
            except (ValueError,UnicodeError,binascii.Error):
                return self.reply(401,'Owner credential required',challenge=True)
            try:
                private_database(path)
                with Store(path) as store:
                    owner = _owner(store)
                    if not owner or owner['uid'] != os.geteuid() or not _matches(owner,token):
                        return self.reply(401,'Invalid owner credential',challenge=True)
                    data = snapshot(store)
                    # Recheck credential before returning sensitive data.
                    if not _matches(_owner(store),token):
                        return self.reply(401,'Credential changed',challenge=True)
            except (DomainError,OSError):
                return self.reply(503,'Local database unavailable')
            except Exception:
                return self.reply(503,'Local database unavailable')
            if self.path == '/api/status': return self.reply(200,canonical(data),'application/json; charset=utf-8')
            return self.reply(200,render(data),'text/html; charset=utf-8')
        do_HEAD = do_GET
        def do_POST(self): self.reply(405,'Read only')
        do_PUT = do_DELETE = do_PATCH = do_POST
    return HTTPServer(('127.0.0.1',port),Handler)

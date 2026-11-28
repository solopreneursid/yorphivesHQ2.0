import copy
import json
import tempfile
import unittest
from pathlib import Path
from hq.core import Store, DomainError
from hq.finance import Finance, project, CASES, FIELDS
from hq.strategy import Strategy, DIMENSIONS
from hq.security import Reviewers
from hq.console import snapshot, render


def assumptions(units=100, price=1000, variable=300, fixed=20000, startup=100000, cash=150000):
    return dict(zip(FIELDS,(units,price,variable,fixed,startup,cash)))

class CalculationTests(unittest.TestCase):
    def test_profitable_and_payback(self):
        p=project(assumptions(),12)
        self.assertEqual(p['monthly_revenue_paise'],100000)
        self.assertEqual(p['unit_contribution_paise'],700)
        self.assertEqual(p['monthly_operating_result_paise'],50000)
        self.assertEqual(p['break_even_units'],29)
        self.assertEqual(p['startup_payback_month'],2)
        self.assertEqual(p['closing_cash_paise'],650000)
        self.assertEqual(p['horizon_net_result_paise'],500000)
        self.assertIsNone(p['first_cash_shortfall_month'])
        self.assertEqual(p['peak_funding_gap_paise'],0)
    def test_loss_and_zero_margin(self):
        p=project(assumptions(units=20, price=300,variable=300,cash=150000),4)
        self.assertIsNone(p['break_even_units']);self.assertIsNone(p['startup_payback_month'])
        self.assertEqual(p['first_cash_shortfall_month'],3);self.assertEqual(p['peak_funding_gap_paise'],30000)
        self.assertEqual(p['closing_cash_paise'],-30000)
    def test_immediate_gap_and_recovery(self):
        p=project(assumptions(cash=0),12)
        self.assertEqual(p['first_cash_shortfall_month'],0);self.assertEqual(p['peak_funding_gap_paise'],100000)
        self.assertEqual(p['closing_cash_paise'],500000)
    def test_zero_cost_and_negative_margin(self):
        p=project(assumptions(units=0,price=0,variable=0,fixed=0,startup=0,cash=0),1)
        self.assertEqual(p['break_even_units'],0);self.assertEqual(p['startup_payback_month'],0)
        self.assertIsNone(project(assumptions(price=0),1)['break_even_units'])
    def test_input_validation(self):
        for v in (-1, True, 0.5, 10**13):
            with self.assertRaises(DomainError):project(assumptions(price=v),12)
        for m in (0,37,True,1.5):
            with self.assertRaises(DomainError):project(assumptions(),m)
        with self.assertRaises(DomainError):project({},12)

class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'hq.sqlite3',create=True);self.addCleanup(self.store.db.close)
        self.strategy=Strategy(self.store);self.f=Finance(self.store);self.r=Reviewers(self.store)
        self.reviewer=self.r.enroll('test reviewer')
        self.eid=self.store.add_evidence('collector','fixture','synthetic input')
        self.oid=self.propose()
    def propose(self,**kwargs):
        return self.strategy.propose(title='Fixture opportunity',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions=dict.fromkeys(DIMENSIONS,[]),**kwargs)
    def scenarios(self,refs=None):
        return {case:{'values':assumptions(units=units),'evidence':{k:list(refs or []) for k in FIELDS},'rationale':'synthetic test only'} for case,units in zip(CASES,(10,100,200))}
    def create(self,scenarios=None,**kwargs):
        return self.f.create(self.oid,'Fixture model',12,scenarios if scenarios is not None else self.scenarios(),**kwargs)
    def review(self,verdict='accepted'):
        return self.r.review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],self.eid,verdict,'fixture review')
    def test_no_data_or_authority(self):
        self.assertEqual(self.f.list(),[]);self.create()
        p=self.f.list()[0];self.assertEqual(p['state'],'research_required');self.assertEqual(len(p['gaps']),18)
        self.assertEqual(p['authorization'],'none');self.assertFalse(p['forecast_verified']);self.assertEqual(p['external_budget_inr_paise'],0)
    def test_pin_review_and_revise(self):
        self.review();mid=self.create(self.scenarios([self.eid]));self.assertEqual(self.f.list()[0]['state'],'evidence_linked_projection')
        self.review();self.assertEqual(self.f.list()[0]['state'],'research_required')
        self.create(self.scenarios([self.eid]),supersedes=mid)
        self.assertEqual([m['state'] for m in self.f.list()],['superseded','evidence_linked_projection'])
        self.r.revoke(self.reviewer['reviewer_id']);self.assertEqual(self.f.list()[1]['state'],'research_required')
    def test_operator_review_not_authenticated(self):
        self.store.review('operator',self.eid,'accepted','fixture');self.create(self.scenarios([self.eid]))
        self.assertEqual(len(self.f.list()[0]['gaps']),18)
    def test_invalid_data_no_append(self):
        for scenario in (self.scenarios(['unknown']),{}, self.scenarios()):
            if scenario and scenario['base']['evidence']['monthly_units']==[]:scenario['base']['values']['monthly_units']=10**9
            with self.assertRaises(DomainError):self.create(scenario)
        s=self.scenarios();s['downside']['values']['monthly_units']=300
        with self.assertRaises(DomainError):self.create(s)
        self.assertEqual(self.f.list(),[])
    def test_superseded_opportunity_and_projection(self):
        mid=self.create();self.create(supersedes=mid)
        with self.assertRaises(DomainError):self.create(supersedes=mid)
        self.propose(supersedes=self.oid)
        self.assertEqual(self.f.list()[1]['state'],'reassessment_required')
        with self.assertRaises(DomainError):self.create()
    def test_console_actual_records_and_escape(self):
        self.f.create(self.oid,'<script>finance</script>',12,self.scenarios())
        s=snapshot(self.store);self.assertEqual(len(s['financial_projections']),1);self.assertEqual(s['financial_projections'][0]['base_monthly_operating_result_paise'],50000)
        self.assertIn('&lt;script&gt;finance&lt;/script&gt;',render(s));self.assertNotIn('<script>',render(s))
    def test_backup_retains_financial_projection(self):
        self.create();dst=Path(self.tmp.name)/'backup.sqlite3';self.store.backup(dst)
        with Store(dst) as s:self.assertEqual(Finance(s).list(),self.f.list())

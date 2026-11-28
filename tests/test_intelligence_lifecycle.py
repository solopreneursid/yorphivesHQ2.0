"""Full current-repository integration: strategy, experiments, cash ledger and reconciliation."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from hq.core import Store, DomainError, canonical
from hq.security import Reviewers
from hq.strategy import Strategy, DIMENSIONS
from hq.lab import Lab
from hq.finance import Finance, CASES, FIELDS
from hq.accounting import Accounting
from hq.intelligence import learning_context
from hq.variance import compare


class IntelligenceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'hq.db',create=True);self.addCleanup(self.store.db.close)
        self.reviewer=Reviewers(self.store).enroll('fixture evidence reviewer')
        self.critic=Reviewers(self.store).enroll('fixture strategic critic')
    def reviewed(self,source,text):
        eid=self.store.add_evidence('owner',source,text)
        Reviewers(self.store).review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'accepted','fixture review only');return eid
    def opportunity(self,supersedes=None):
        eid=self.reviewed('fixture research','Synthetic inputs for integration test only')
        oid=Strategy(self.store).propose(title='Fixture opportunity',customer='Fixture customer',problem='Fixture problem',approach='Fixture approach',counterargument='Unverified demand',validation='Fixture test',dimensions={d:[eid] for d in DIMENSIONS},supersedes=supersedes)
        Strategy(self.store).critique(self.critic['reviewer_id'],self.critic['reviewer_credential'],oid,'advance','Fixture review')
        return oid,eid
    def test_strategy_experiment_revision_learning(self):
        oid,_=self.opportunity();lab=Lab(self.store)
        eid=lab.plan(oid,'Fixture hypothesis','responses','count','at_least',5,'Fixture protocol')
        evidence=self.reviewed('fixture measurement','Synthetic measurement: 3')
        lab.result(eid,3,evidence,'Not independently verified')
        revised,_=self.opportunity(supersedes=oid)
        context=learning_context(self.store,revised)
        self.assertEqual(len(context['outcomes']),1);self.assertTrue(context['outcomes'][0]['prior_revision']);self.assertFalse(context['outcomes'][0]['threshold_met'])
    def test_finance_accounting_reconciliation_variance(self):
        oid,eid=self.opportunity()
        values={'monthly_units':10,'price_paise':1000,'variable_cost_paise':200,'monthly_fixed_paise':1000,'startup_paise':2000,'opening_cash_paise':0}
        mid=Finance(self.store).create(oid,'Fixture forecast',2,{case:{'values':values,'evidence':{k:[eid] for k in FIELDS},'rationale':'Fixture inputs'} for case in CASES})
        rows=[{'reference':'fixture-in','day':'2024-01-05','direction':'inflow','paise':9000},{'reference':'fixture-out','day':'2024-01-06','direction':'outflow','paise':4000}]
        for row in rows:
            receipt=self.reviewed('cash:'+row['reference'],'Fixture receipt')
            Accounting(self.store).record(row['reference'],row['day'],row['direction'],row['paise'],receipt,'Fixture transaction')
        statement={'start':'2024-01-01','end':'2024-01-31','currency':'INR','rows':rows};serialized=canonical(statement);fingerprint=hashlib.sha256(serialized.encode()).hexdigest()
        statement_id=self.reviewed('bank-statement:'+fingerprint,serialized)
        scope={'projection_id':mid,'scenario':'base','first_month':'2024-01-01','month':1,'statement_sha256':fingerprint,'assertion':'all statement movements attributed to this projection scope'};serialized=canonical(scope)
        scope_id=self.reviewed('projection-scope:'+hashlib.sha256(serialized.encode()).hexdigest(),serialized)
        result=compare(self.store,mid,'base','2024-01-01',1,statement,statement_id,scope_id)
        self.assertEqual(result['net_movement_variance_paise'],0);self.assertFalse(result['is_profit']);self.assertFalse(result['scope_independently_verified']);self.assertFalse(result['projection_recorded_before_period'])
        with self.assertRaises(DomainError):compare(self.store,mid,'upside','2024-01-01',1,statement,statement_id,scope_id)
        Reviewers(self.store).revoke(self.reviewer['reviewer_id'])
        with self.assertRaises(DomainError):compare(self.store,mid,'base','2024-01-01',1,statement,statement_id,scope_id)

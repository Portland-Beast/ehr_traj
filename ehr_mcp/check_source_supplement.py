"""Boundary and provenance checks for previously omitted sources; synthetic only."""
import unittest
from datetime import datetime
from .history_sources import Projection


def projection(boundary='2001-01-05', current='now'):
    p = Projection.__new__(Projection)
    p.patient='patient'; p.current=current; p.current_only=False
    p.start=datetime.fromisoformat('2001-01-04'); p.boundary=datetime.fromisoformat(boundary)
    p.ed={'ed-old':'old','ed-now':'now'}; p.icu={}; p.visits={'old':None,'now':None}
    p.result=[]; p.clean=lambda x:x
    tables={
        'ed/edstays':[
            dict(stay_id='ed-old',outtime='2001-01-02'),
            dict(stay_id='ed-now',outtime='2001-01-05')],
        'ed/triage':[dict(stay_id='ed-now',chiefcomplaint='shortness of breath',heartrate='110')],
        'hosp/admissions':[
            dict(hadm_id='old',dischtime='2001-01-02'),dict(hadm_id='now',dischtime='2001-01-05')],
        'hosp/d_icd_diagnoses':[dict(icd_code='I26',icd_version='10',long_title='Pulmonary embolism')],
        'hosp/diagnoses_icd':[
            dict(hadm_id='old',icd_code='I26',icd_version='10'),
            dict(hadm_id='now',icd_code='I26',icd_version='10')],
        'ed/diagnosis':[dict(stay_id='ed-old',icd_title='PE'),dict(stay_id='ed-now',icd_title='PE')],
    }
    p.read=lambda table:iter(tables.get(table,[]))
    return p


class SourceSupplementTests(unittest.TestCase):
    def test_triage_never_appears_before_or_at_its_conservative_bound(self):
        for boundary in ['2001-01-04','2001-01-05']:
            p=projection(boundary);p.emergency();self.assertEqual(p.result,[])
        p=projection('2001-01-06');p.emergency()
        self.assertEqual(len(p.result),1)
        self.assertIn('chiefcomplaint=shortness of breath',p.result[0].text)
        self.assertIn('heartrate=110',p.result[0].text)
        self.assertIn('时刻未知',p.result[0].source)
        self.assertEqual(p.result[0].released,datetime(2001,1,5))

    def test_current_final_codes_never_become_current_clinical_findings(self):
        p=projection('2001-01-06');p.historical_codes()
        self.assertEqual(len(p.result),2)
        self.assertTrue(all(r.visit=='old' for r in p.result))
        self.assertTrue(all('发布时间未知' in r.source for r in p.result))
        self.assertIn('Pulmonary embolism',p.result[0].text)
        p=projection('2001-01-06');p.current_only=True;p.historical_codes()
        self.assertEqual(p.result,[])


if __name__=='__main__': unittest.main()

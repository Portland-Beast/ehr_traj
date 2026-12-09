"""Exercise interval submissions and source-span validation through the live entry point."""
import unittest
from datetime import datetime, timedelta

from guidance.pe_wells import REGISTRY
from .live_session import Encounter, Denied
from .history_sources import SourceRow


class IntervalTest(unittest.TestCase):
    def setUp(self):
        start = datetime(2000, 1, 1)
        note = 'x' * 300 + 'prior DVT' + 'y' * 300
        row = SourceRow('current', start, start, 'note/test', note, '1', 'note')
        self.session = Encounter(start, start + timedelta(hours=1), [row], 'current')
        record = self.session.call('read_current', {})['records'][0]
        self.eid = record['evidence_id']
        self.guide = self.session.call('lookup_guidance', {'query':'NG158'})['passages'][0]['id']

    def args(self, choice, **items):
        states = dict.fromkeys(REGISTRY['criteria'], 'no')
        states.update(items)
        return dict(choice=choice, wells_items=states, in_population='yes', ctpa_eligible='yes',
                    evidence_ids=[self.eid], guideline_ids=[self.guide],
                    item_evidence={k:[dict(id=self.eid,start=0,end=1)] for k,v in states.items() if v!='unknown'})

    def test_four_and_below(self):
        a = self.args('d_dimer_first', dvt_signs='yes', haemoptysis='unknown')
        self.assertEqual(self.session.call('submit_answer', a)['score_range'], [3,4])

    def test_strictly_above(self):
        a = self.args('direct_ctpa', dvt_signs='yes', prior_dvt_or_pe='yes', haemoptysis='unknown')
        self.assertEqual(self.session.call('submit_answer', a)['score_range'], [4.5,5.5])

    def test_crossing_and_visibility(self):
        a = self.args('d_dimer_first', dvt_signs='yes', malignancy='yes', tachycardia='unknown')
        with self.assertRaisesRegex(Denied, 'unsupported_branch'):
            self.session.call('submit_answer', a)
        a['choice'] = 'abstain'
        a['item_evidence']['dvt_signs'][0].update(start=300,end=309)
        with self.assertRaisesRegex(Denied, 'unread_evidence_span'):
            self.session.call('submit_answer', a)
        found = self.session.call('read_record', dict(evidence_id=self.eid, find='prior DVT'))
        self.assertEqual([found['match_start'],found['match_end']], [300,309])
        self.assertEqual(self.session.call('submit_answer', a)['score_range'], [4,5.5])

    def test_eligibility_and_exact_four(self):
        a = self.args('d_dimer_first', dvt_signs='yes', malignancy='yes')
        a['ctpa_eligible'] = 'unknown'
        with self.assertRaisesRegex(Denied, 'unsupported_branch'):
            self.session.call('submit_answer', a)
        a['ctpa_eligible'] = 'yes'
        self.assertEqual(self.session.call('submit_answer', a)['score_range'], [4,4])


if __name__ == '__main__':
    unittest.main()

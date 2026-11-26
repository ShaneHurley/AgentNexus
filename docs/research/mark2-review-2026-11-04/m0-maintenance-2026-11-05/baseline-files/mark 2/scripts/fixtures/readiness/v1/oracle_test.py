import copy,json,unittest
from readiness import assess_game
from render import render_readiness

class ReadinessOracle(unittest.TestCase):
    def setUp(self):
        self.g={'id':'g','home':'A','away':'B','input_time':10}
        self.q={'id':'q','game_id':'g','home':'A','away':'B','published_at':15,'observed_at':16,'home_price':-110,'away_price':-110,'home_line':-3.5,'away_line':3.5}
    def report(self, **changes): return assess_game(self.g,[dict(self.q,**changes)],20)
    def test_valid_exact(self):
        self.assertEqual(self.report(),dict(game_id='g',cutoff=20,forecast_ready=True,quote_ready=True,ready=True,quote_id='q',reasons=[]))
    def test_missing_input(self):
        self.g.pop('input_time');r=self.report();self.assertFalse(r['forecast_ready']);self.assertTrue(r['quote_ready']);self.assertEqual(r['reasons'],['missing_input_time'])
    def test_future_input(self):
        self.g['input_time']=21;self.assertEqual(self.report()['reasons'],['future_inputs'])
    def test_missing_price(self): self.assertEqual(self.report(home_price=None)['reasons'],['missing_price'])
    def test_missing_publication(self): self.assertEqual(self.report(published_at=None)['reasons'],['missing_quote_time'])
    def test_future_publication(self): self.assertEqual(self.report(published_at=21)['reasons'],['after_cutoff'])
    def test_stale(self): self.assertEqual(self.report(observed_at=9)['reasons'],['stale_quote'])
    def test_opponents(self): self.assertEqual(self.report(away='C')['reasons'],['opponent_mismatch'])
    def test_unpaired(self): self.assertEqual(self.report(away_line=4)['reasons'],['unpaired_lines'])
    def test_conflict(self):
        r=assess_game(self.g,[self.q,dict(self.q,id='q2',home_price=-120)],20);self.assertFalse(r['quote_ready']);self.assertEqual(r['reasons'],['conflicting_quotes']);self.assertIsNone(r['quote_id'])
    def test_future_append_invariance(self):
        a=assess_game(self.g,[self.q],20);b=assess_game(self.g,[self.q,dict(self.q,id='later',published_at=30,observed_at=30,home_price=None)],20);self.assertEqual(a,b)
    def test_no_quote(self): self.assertEqual(assess_game(self.g,[],20)['reasons'],['no_quote'])
    def test_render_and_immutability(self):
        before=copy.deepcopy((self.g,self.q));r=self.report();original=copy.deepcopy(r);self.assertEqual(render_readiness(r),json.dumps(original,sort_keys=True,separators=(',',':'))+'\n');self.assertEqual(r,original);self.assertEqual((self.g,self.q),before)

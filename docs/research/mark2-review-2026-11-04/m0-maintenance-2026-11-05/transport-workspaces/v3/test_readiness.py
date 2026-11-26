import unittest
from readiness import assess_game
class AdditionalCase(unittest.TestCase):
 def test_no_quote(self):
  self.assertEqual(assess_game({'id':'g','home':'A','away':'B','input_time':1},[],2)['reasons'],['no_quote'])

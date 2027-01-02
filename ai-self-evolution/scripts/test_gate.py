import unittest, copy
from gate import decide
class GateTests(unittest.TestCase):
    def setUp(self): self.r={'baseline_locked':True,'protected':True,'improvement_verified':True,'tests':[{'status':'pass','cases':1,'exit_code':0,'evidence':'raw.log'}]}
    def test_accept(self): self.assertEqual(decide(self.r),'accept_candidate')
    def test_zero(self): self.r['tests'][0]['cases']=0; self.assertEqual(decide(self.r),'blocked')
    def test_fail(self): self.r['tests'][0]['status']='fail'; self.assertEqual(decide(self.r),'reject')
    def test_timeout(self): self.r['tests'][0]['status']='timeout'; self.assertEqual(decide(self.r),'blocked')
    def test_protection(self): self.r['protected']=False; self.assertEqual(decide(self.r),'reject')
    def test_no_gain(self): self.r['improvement_verified']=False; self.assertEqual(decide(self.r),'no_gain')
    def test_missing(self): self.r['tests'][0]['evidence']=''; self.assertEqual(decide(self.r),'blocked')
    def test_empty(self): self.r['tests']=[]; self.assertEqual(decide(self.r),'blocked')
if __name__=='__main__': unittest.main()

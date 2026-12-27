"""Tests of saved outputs and algebraic/data integrity on the pinned sample."""
import hashlib
import json
from pathlib import Path
import unittest
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

class TestStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = pd.read_csv(ROOT/'data/monthly_panel.csv')
        cls.main = pd.read_csv(ROOT/'results/primary_decomposition.csv')
        cls.rolling = pd.read_csv(ROOT/'results/rolling_yoy.csv')
        cls.summary = json.loads((ROOT/'results/summary.json').read_text())

    def test_balanced_panel(self):
        p = self.panel
        self.assertEqual(len(p), 738)
        self.assertEqual(p.country.nunique(), 9)
        self.assertEqual(p.month.nunique(), 82)
        self.assertFalse(p.duplicated(['country','month']).any())
        self.assertFalse(p.isna().any().any())
        self.assertEqual(p.month.min(), '2020-02')
        self.assertEqual(p.month.max(), '2026-11')
        self.assertEqual(p.days.sum(), 22455)
        self.assertTrue((pd.PeriodIndex(p.month, freq='M').days_in_month==p.days).all())
        np.testing.assert_allclose(p.proxy+p.non_ai_proxy,p.jpi,rtol=1e-9)

    def test_exact_accounting(self):
        for z in [self.main,self.rolling]:
            np.testing.assert_allclose(z.share_log_change,z.numerator_log_change+z.denominator_log_change,atol=1e-8)
            np.testing.assert_array_equal(z.actual_minus_constant_volume_pp.gt(0),z.ai_proxy_growth_pct.gt(0))

    def test_findings(self):
        self.assertEqual(int(self.main.share_growth_pct.gt(0).sum()),9)
        self.assertEqual(int(self.main.ai_proxy_growth_pct.gt(0).sum()),9)
        self.assertEqual(int(self.main.jpi_growth_pct.lt(0).sum()),5)
        self.assertAlmostEqual(self.main.ai_proxy_growth_pct.median(),44.0216657,places=5)
        self.assertEqual(len(self.rolling),630)
        self.assertEqual(int(self.rolling.share_growth_pct.gt(0).sum()),427)
        self.assertEqual(int((self.rolling.share_growth_pct.gt(0)&self.rolling.ai_proxy_growth_pct.le(0)).sum()),64)

    def test_contamination_threshold(self):
        z = self.main
        remaining = (1+z.ai_proxy_growth_pct/100)*(1-z.current_non_demand_threshold_pct/100)-1
        np.testing.assert_allclose(remaining,0,atol=1e-8)
        sens = pd.read_csv(ROOT/'results/contamination_sensitivity.csv')
        counts = sens.groupby('endpoint_non_demand_pct').adjusted_proxy_growth_pct.apply(lambda x: x.gt(0).sum())
        self.assertEqual(counts.tolist(),[9,9,8,5,3,1,1,0])

    def test_source_manifest(self):
        manifest=json.loads((ROOT/'data/source_manifest.json').read_text())
        self.assertEqual(len(manifest),10)
        for entry in manifest:
            self.assertEqual(len(entry['sha256']),64)
            self.assertGreater(entry['bytes'],1000)
            local = ROOT/'.raw_cache'/entry['file']
            if local.exists():
                self.assertEqual(hashlib.sha256(local.read_bytes()).hexdigest(),entry['sha256'])

    def test_policy_diagnostic(self):
        self.assertEqual(self.summary['policy_prior_months'],70)
        self.assertEqual(self.summary['policy_prior_months_as_extreme'],0)
        self.assertAlmostEqual(self.summary['policy_jan_excess_log_points'],20.53698275,places=5)

if __name__ == '__main__':
    unittest.main()

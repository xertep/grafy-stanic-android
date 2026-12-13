import unittest
from datetime import datetime

from main import LOCAL_TZ, REGIONS, REGION_MEASUREMENTS, _individual_figure, _regional_figure


class DataAndGraphTests(unittest.TestCase):
    def test_exact_regions_and_measurements_are_present(self):
        self.assertEqual(set(REGIONS), {"JM", "VY", "ZL"})
        self.assertEqual(set(REGION_MEASUREMENTS.values()), {"T", "TPM", "Fprum", "Fmax", "SRA10M", "H"})
        self.assertEqual(len(REGIONS["JM"]["full"]), 15)
        self.assertEqual(len(REGIONS["JM"]["precip_only"]), 7)
        self.assertEqual(len(REGIONS["VY"]["full"]), 18)
        self.assertEqual(len(REGIONS["VY"]["precip_only"]), 16)
        self.assertEqual(len(REGIONS["ZL"]["full"]), 25)
        self.assertEqual(len(REGIONS["ZL"]["precip_only"]), 6)

    def test_dst_offsets_are_local_czech_times(self):
        winter = datetime(2026, 1, 15, 12, tzinfo=LOCAL_TZ)
        summer = datetime(2026, 7, 15, 12, tzinfo=LOCAL_TZ)
        self.assertEqual(winter.utcoffset().total_seconds(), 3600)
        self.assertEqual(summer.utcoffset().total_seconds(), 7200)

    def test_daily_precipitation_resets_on_local_date(self):
        a = datetime(2026, 5, 1, 23, 50, tzinfo=LOCAL_TZ)
        b = datetime(2026, 5, 2, 0, 0, tzinfo=LOCAL_TZ)
        raw = {"Stanice": [(a, 1.2), (b, 0.4)]}
        fig, axes, valid, annotation, unit = _regional_figure("JM", "SRA10M", raw)
        y = list(valid[0][1])
        self.assertEqual([round(value, 1) for _, value in y], [1.2, 0.4])
        self.assertEqual(unit, "mm")
        import matplotlib.pyplot as plt
        plt.close(fig)

    def test_all_regional_choices_and_individual_graph_render(self):
        dt = datetime(2026, 6, 1, 12, tzinfo=LOCAL_TZ)
        raw = {"Stanice": [(dt, 1.0), (dt.replace(hour=13), 2.0)]}
        import matplotlib.pyplot as plt
        for element in REGION_MEASUREMENTS.values():
            fig, axes, valid, annotation, unit = _regional_figure("JM", element, raw)
            self.assertTrue(axes)
            self.assertEqual(len(valid), 1)
            plt.close(fig)
        elements = ["T", "TPM", "Fprum", "Fmax", "H", "SSV10M", "D", "P", "SRA10M", "SCEa"]
        records = [(dt, code, 1.5) for code in elements]
        fig, axes, returned = _individual_figure("Stanice", {"elevation": 250}, records)
        self.assertEqual(len(returned), len(elements))
        self.assertGreaterEqual(len(axes), 8)
        plt.close(fig)


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class TestBizSourceAuto(unittest.TestCase):
    def test_biz_page_refreshes_in_the_background_and_exposes_scoped_export(self):
        source = (ROOT / "frontend" / "components" / "BizMessages.vue").read_text(encoding="utf-8")

        self.assertIn('dataset="biz"', source)
        self.assertIn('class="fa-solid fa-file-export"', source)
        self.assertIn(":username=\"selectedBizAccount?.username || ''\"", source)
        self.assertIn("refreshSelectedMessagesInBackground", source)
        self.assertIn("silent: true", source)
        realtime_block = source.split("const syncAllBizRealtime", 1)[1].split("const queueRealtimeBizRefresh", 1)[0]
        self.assertNotIn("resetMessagesState()", realtime_block)
        self.assertNotIn("loadingAccounts.value = true", realtime_block)


if __name__ == "__main__":
    unittest.main()

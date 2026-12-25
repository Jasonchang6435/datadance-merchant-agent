import os
import shutil
import unittest
from unittest.mock import patch

from scripts.membership.verify import HOLDER, TRANSFER, calldata, local_test, plan


class HarnessTests(unittest.TestCase):
    def test_rejects_wrong_artifact_before_parsing(self):
        with patch("scripts.membership.verify.subprocess.check_output", return_value=b"{}"):
            with self.assertRaisesRegex(ValueError, "artifact_changed"):
                plan("not-used")

    def test_mint_layout_and_transfer_signature(self):
        data = calldata("mint(uint256,bytes32)", ["uint256","bytes32"], [1,HOLDER])
        self.assertEqual(data[10:], format(1, "064x") + HOLDER.hex())
        self.assertEqual(TRANSFER, "0xbc7a322f72742a0c810e1f76615f57ed3a5bbfcbd956d3d451b3158968faace9")

    @unittest.skipUnless(os.getenv("MEMBERSHIP_LOCAL_SDK") and shutil.which("anvil"),
                         "requires pinned SDK checkout and Anvil")
    def test_local_node(self):
        from merchant_mvp.workbench import MANIFEST, membership
        spec = plan(os.environ["MEMBERSHIP_LOCAL_SDK"])
        for key in ("runtime", "creation"):
            self.assertTrue(membership.matches(spec[key], MANIFEST["spec"], key))
            self.assertFalse(membership.matches("0x00", MANIFEST["spec"], key))
        for key in spec.keys() - {"runtime", "creation"}:
            self.assertEqual(spec[key], MANIFEST["spec"][key])
        result = local_test(spec)
        self.assertTrue(result["runtime_matches"] and result["holder_matches"])
        self.assertEqual(result["transfer_events"], 1)
        self.assertTrue(result["duplicate_reverted"] and result["non_owner_reverted"])

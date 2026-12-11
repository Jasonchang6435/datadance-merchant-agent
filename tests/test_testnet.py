import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from eth_account import Account

from merchant_mvp.testnet import (ALLOWED, PreflightError, Rpc, load_profile,
                                   local_key_check, preflight, runtime_value, simulate_wallets)

def profile_data():
    return {"mode":"evm_testnet_readonly","chain_id":12345,"genesis_hash":"0x"+"a"*64,
            "rpc_url_env":"MERCHANT_TESTNET_RPC","min_native_wei":20,
            "wallets":{name:"0x"+str(i)*40 for i,name in enumerate(("operator","approver","recipient"),1)},
            "contracts":{"membership":"0x"+"a"*40,"token":"0x"+"b"*40}}

class TestnetTests(unittest.TestCase):
    def test_template_is_inert(self):
        with self.assertRaisesRegex(PreflightError,"set_verified_testnet_chain_id"):
            load_profile("config/testnet.example.json")

    def test_profile_requires_separation_and_mode(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"test.json"
            obj=profile_data()
            f.write_text(json.dumps(obj))
            self.assertEqual(load_profile(f),obj)
            obj["wallets"]["approver"]=obj["wallets"]["operator"]
            f.write_text(json.dumps(obj))
            with self.assertRaisesRegex(PreflightError,"duplicate_wallet_address"):
                load_profile(f)
            obj["chain_id"]=1
            f.write_text(json.dumps(obj))
            with self.assertRaisesRegex(PreflightError,"set_verified_testnet_chain_id"):
                load_profile(f)

    def test_preflight_checks_chain_code_and_native_balance(self):
        cfg=profile_data()
        calls=[]
        def rpc(method,params):
            calls.append((method,params))
            if method=="eth_chainId": return "0x3039"
            if method=="eth_getBlockByNumber": return {"number":"0x0","hash":cfg["genesis_hash"]}
            if method=="eth_getBalance": return "0x99" if params[0]==cfg["wallets"]["operator"] else "0x0"
            if method=="eth_getCode": return "0x6000"
            self.fail(method)
        result=preflight(cfg,rpc)
        self.assertTrue(result["ready_for_further_review"])
        self.assertFalse(result["broadcast"])
        self.assertEqual(result["wallets"]["recipient"]["native_wei"],"0")
        self.assertEqual(set(m for m,_ in calls),ALLOWED)
        self.assertEqual(calls[1],("eth_getBlockByNumber",["0x0",False]))

    def test_wrong_identity_stops_before_addresses_are_sent(self):
        for expected,values in (("chain_id_mismatch",["0x2"]),
                                ("genesis_hash_mismatch",["0x3039",{"number":"0x0","hash":"0x"+"c"*64}])):
            calls=[]
            def read(method,params):
                calls.append(method)
                return values[len(calls)-1]
            with self.assertRaisesRegex(PreflightError,expected):
                preflight(profile_data(),read)
            self.assertNotIn("eth_getBalance",calls)
            self.assertNotIn("eth_getCode",calls)

    def test_rpc_mutation_and_plain_http_refused(self):
        with self.assertRaisesRegex(PreflightError,"rpc_must_be_https"):
            Rpc("http://example.invalid")
        with patch("merchant_mvp.testnet.build_opener") as opener:
            with self.assertRaisesRegex(PreflightError,"rpc_method_blocked"):
                Rpc("https://example.invalid")("eth_sendRawTransaction",[])
            opener.return_value.open.assert_not_called()

    def test_local_key_is_scoped_and_private(self):
        wallet=Account.create()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"wallet.key"
            p.write_text(wallet.key.hex())
            os.chmod(p,0o600)
            self.assertEqual(local_key_check(p,wallet.address)["address"],wallet.address)
            with self.assertRaisesRegex(PreflightError,"wallet_address_mismatch"):
                local_key_check(p,"0x"+"a"*40)
            os.chmod(p,0o644)
            with self.assertRaisesRegex(PreflightError,"key_file_must_be_owner_only"):
                local_key_check(p,wallet.address)
            s=Path(d)/"link.key"
            s.symlink_to(p)
            with self.assertRaisesRegex(PreflightError,"invalid_or_unreadable_local_key"):
                local_key_check(s,wallet.address)

    def test_offline_wallets_are_distinct_and_signature_is_local(self):
        result=simulate_wallets()
        self.assertTrue(result["operator_signature_verified"])
        self.assertTrue(result["not_approver_signature"])
        self.assertTrue(result["unique_roles"])
        self.assertFalse(result["broadcast"])
        self.assertEqual(set(result),{"mode","wallets","unique_roles","operator_signature_verified",
                                     "not_approver_signature","broadcast"})

    def test_env_file_is_optional_literal_and_not_executed(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {}, clear=True):
            file=Path(d)/".env"
            file.write_text("MERCHANT_TESTNET_RPC='https://example.invalid/x?y=3'\nMERCHANT_TESTNET_KEY_FILE=${HOME}/test.key\n")
            self.assertEqual(runtime_value("MERCHANT_TESTNET_RPC",file),"https://example.invalid/x?y=3")
            self.assertEqual(runtime_value("MERCHANT_TESTNET_KEY_FILE",file),"${HOME}/test.key")
            with patch.dict(os.environ,{"MERCHANT_TESTNET_RPC":"https://configured.invalid"}):
                self.assertEqual(runtime_value("MERCHANT_TESTNET_RPC",file),"https://configured.invalid")
            self.assertEqual(runtime_value("MERCHANT_TESTNET_RPC"),"")

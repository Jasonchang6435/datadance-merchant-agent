import unittest
from copy import deepcopy
from scripts.membership import reconcile as m


class DoubleCheck(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.a, self.owner = "0x" + "ab"*20, "0x" + "cd"*20
        self.pair = {"deploy": "0x"+"11"*32, "mint":"0x"+"22"*32}
        self.spec = {"creation":"0x1234", "runtime":"0x5678", "mint":"0xabcd",
                     "supply":"s", "owner":"o", "holder":"h",
                     "topics":["0x"+format(i,"064x") for i in (3,0,2,1)]}
        self.genesis = m.GENESIS
        self.runtime = self.spec["runtime"]
        self.log = {"address":self.a,"topics":self.spec["topics"],"data":"0x"}
        self.rows = [{"c_logs":deepcopy(self.log)}]
        self.status = "0x1"
        self.code = 0
        self.caller = self.owner

    def send(self, url, body):
        self.calls.append(url)
        if url == m.RPC:
            method, args = body["method"], body["params"]
            if method == "eth_chainId":
                result = "0xaddc"
            elif method == "eth_getBlockByNumber":
                result = {"number":args[0],"hash":self.genesis if args[0]=="0x0" else "0x"+"aa"*32}
            elif method == "eth_getTransactionReceipt":
                deploy = args[0] == self.pair["deploy"]
                result = dict(transactionHash=args[0], blockNumber="0x1" if deploy else "0x2",
                              blockHash="0x"+"aa"*32, status=self.status, contractAddress=self.a if deploy else None,
                              logs=[] if deploy else [self.log])
            elif method == "eth_getTransactionByHash":
                deploy = args[0] == self.pair["deploy"]
                result = {"hash": args[0], "blockHash":"0x"+"aa"*32,
                          "input": self.spec["creation" if deploy else "mint"], "value":"0x0",
                          "from":self.owner if deploy else self.caller, "to":None if deploy else self.a}
            elif method == "eth_getCode":
                result = self.runtime
            elif method == "eth_call":
                result = {"s":self.spec["topics"][3],"h":self.spec["topics"][2],
                          "o":"0x"+"00"*12+self.owner[2:]}[args[0]["data"]]
            else:
                self.fail(method)
            return {"jsonrpc":"2.0","id":1,"result":result}
        digest = url.rsplit("/",1)[1]
        deploy = digest == self.pair["deploy"]
        if "/transaction/of/hash/" in url:
            data = dict(c_tx_hash=digest, c_status=1, c_block=1 if deploy else 2)
        else:
            self.assertEqual(body, {"page":0})
            rows = [] if deploy else self.rows
            data = dict(Page=0,PageSize=50,Rows=rows,Total=len(rows))
        return {"code": self.code, "data":data}

    def verify(self):
        return m.reconcile(self.pair, self.spec, self.send)

    def test_matched_does_not_claim_finality(self):
        r = self.verify()
        self.assertEqual((r["outcome"],r["mint_logs"],r["finality"]), ("matched",1,"not_checked"))
        self.assertFalse(r["broadcast"])

    def test_compact_workbench_spec_checks_bytecode(self):
        import hashlib
        pinned = dict(self.spec)
        for key in ("creation", "runtime"):
            value = bytes.fromhex(pinned.pop(key)[2:])
            pinned[key + "_sha256"] = hashlib.sha256(value).hexdigest()
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["outcome"], "matched")
        self.runtime = "0x0000"
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["reason"], "wrong_runtime")
        pinned["creation_sha256"] = "0" * 64
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["reason"], "unexpected_transaction")

    def test_rejects_invalid_inputs_before_network(self):
        self.pair["mint"] = self.pair["deploy"]
        self.assertEqual(self.verify()["reason"],"same_transaction")
        self.pair["mint"] = "../"
        self.assertEqual(self.verify()["reason"],"invalid_hex")
        self.assertEqual(self.calls,[])

    def test_network_and_receipt_stop_early(self):
        self.genesis = "0x"+"33"*32
        self.assertEqual(self.verify()["reason"],"wrong_genesis")
        self.assertEqual(len(self.calls),2)
        self.genesis = m.GENESIS
        self.status = "0x0"
        self.assertEqual(self.verify()["reason"],"execution_failed")
        self.assertEqual(len(self.calls),5)

    def test_wrong_sender_and_code(self):
        self.caller = self.a
        self.assertEqual(self.verify()["reason"],"wrong_target_or_caller")
        self.caller = self.owner
        self.runtime = "0x"
        self.assertEqual(self.verify()["reason"],"wrong_runtime")
        self.assertTrue(all(url==m.RPC for url in self.calls))

    def test_missing_duplicate_and_denied(self):
        self.rows *= 2
        self.assertEqual(self.verify()["reason"],"logs_differ")
        self.rows.clear()
        self.assertEqual(self.verify()["reason"],"target_logs_missing")
        self.code = 403
        self.assertEqual(self.verify()["reason"],"explore_unavailable")

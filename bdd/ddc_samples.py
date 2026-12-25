"""In-memory RPC and Explore data for unit and behavior tests."""
from copy import deepcopy

from merchant_mvp import ddc_readonly as d
from scripts.membership import reconcile as m


class TokenSample:
    def setUp(self):
        self.calls = []
        log = {"address": d.TOKEN, "topics": ["0x" + "ab" * 32], "data": "0x02"}
        self.rpc = {
            "eth_chainId": d.CHAIN_ID,
            "eth_getBlockByNumber": {"number": "0x0", "hash": d.GENESIS},
            "eth_getTransactionReceipt": {
                "transactionHash": d.TX, "blockNumber": "0x2a", "blockHash": "0x" + "1a" * 32,
                "status": "0x1", "contractAddress": d.TOKEN, "logs": [log],
            },
        }
        self.detail = {"code": 0, "data": {"c_tx_hash": d.TX, "c_block": "42", "c_status": 1}}
        self.logs = {"code": 0, "data": {"Rows": [{"c_logs": deepcopy(log)}], "Total": 1, "Page": 0, "PageSize": 20}}

    def send(self, url, body):
        self.calls.append((url, body))
        if url == d.RPC:
            return {"jsonrpc": "2.0", "id": 1, "result": self.rpc[body["method"]]}
        tx = self.detail["data"]["c_tx_hash"] if self.detail.get("data") else d.TX
        if url == d.EXPLORE + "/transaction/of/hash/" + tx and body == {}:
            return self.detail
        if url == d.EXPLORE + "/logs/in/transaction/" + tx and body == {"page": 0}:
            return self.logs
        raise AssertionError("unexpected request")


class MembershipSample:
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
                raise AssertionError(method)
            return {"jsonrpc":"2.0","id":1,"result":result}
        digest = url.rsplit("/",1)[1]
        deploy = digest == self.pair["deploy"]
        if "/transaction/of/hash/" in url:
            data = dict(c_tx_hash=digest, c_status=1, c_block=1 if deploy else 2)
        else:
            assert body == {"page":0}
            rows = [] if deploy else self.rows
            data = dict(Page=0,PageSize=50,Rows=rows,Total=len(rows))
        return {"code": self.code, "data":data}

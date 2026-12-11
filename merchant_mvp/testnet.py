"""Read-only testnet preparation. No transaction-signing or broadcast capability."""
import argparse
import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import dotenv_values
from eth_account import Account
from eth_account.messages import encode_defunct

ADDRESS=re.compile(r"0x[0-9a-fA-F]{40}\Z")
HASH=re.compile(r"0x[0-9a-fA-F]{64}\Z")
ENV=re.compile(r"[A-Z_][A-Z_0-9]{0,63}\Z")
HEXNONCE=re.compile(r"0x(?:0|[1-9a-f][0-9a-f]*)\Z")
ROLES=("operator","approver","recipient")
CONTRACTS=("membership","token")
ALLOWED={"eth_chainId","eth_getBlockByNumber","eth_getBalance","eth_getCode"}
MAX_RESPONSE=1024*1024

class PreflightError(ValueError):
    pass

def quantity(value):
    if not isinstance(value,str) or HEXNONCE.fullmatch(value) is None or len(value)>66:
        raise PreflightError("invalid_rpc_quantity")
    return int(value,16)

def scoped_addresses(data, names, label):
    if not isinstance(data,dict) or set(data)!=set(names):
        raise PreflightError(f"invalid_{label}_roles")
    values={}
    for name in names:
        address=data[name]
        if not isinstance(address,str) or not ADDRESS.fullmatch(address) or int(address,16)==0:
            raise PreflightError(f"invalid_{label}_{name}_address")
        values[name]=address.lower()
    if len(set(values.values()))!=len(values):
        raise PreflightError(f"duplicate_{label}_address")
    return values

def load_profile(path):
    try:
        with open(path,"rb") as f:
            raw=f.read(16385)
        if len(raw)>16384:
            raise ValueError()
        obj=json.loads(raw)
    except (OSError,ValueError):
        raise PreflightError("invalid_profile_file") from None
    keys={"mode","chain_id","genesis_hash","rpc_url_env","min_native_wei","wallets","contracts"}
    if not isinstance(obj,dict) or set(obj)!=keys or obj["mode"]!="evm_testnet_readonly":
        raise PreflightError("invalid_profile_mode_or_fields")
    chain=obj["chain_id"]
    # 31337 is reserved here for fixture/Anvil. Identity is further checked by genesis hash.
    if type(chain) is not int or chain<=0 or chain>=2**53 or chain in (1,31337):
        raise PreflightError("set_verified_testnet_chain_id")
    genesis=obj["genesis_hash"]
    if not isinstance(genesis,str) or not HASH.fullmatch(genesis) or int(genesis,16)==0:
        raise PreflightError("set_verified_testnet_genesis_hash")
    env=obj["rpc_url_env"]
    if not isinstance(env,str) or not ENV.fullmatch(env):
        raise PreflightError("invalid_rpc_env_name")
    threshold=obj["min_native_wei"]
    if type(threshold) is not int or not 0<threshold<2**256:
        raise PreflightError("invalid_native_threshold")
    obj["wallets"]=scoped_addresses(obj["wallets"],ROLES,"wallet")
    obj["contracts"]=scoped_addresses(obj["contracts"],CONTRACTS,"contract")
    if set(obj["wallets"].values()) & set(obj["contracts"].values()):
        raise PreflightError("wallet_matches_contract")
    return obj

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

class Rpc:
    def __init__(self,url):
        try:
            u=urlsplit(url)
            if u.scheme!="https" or not u.hostname or u.username or u.password or u.fragment:
                raise ValueError()
        except (ValueError,TypeError):
            raise PreflightError("rpc_must_be_https") from None
        self._url=url
        self._opener=build_opener(NoRedirect())

    def __call__(self,method,params):
        if method not in ALLOWED:
            raise PreflightError("rpc_method_blocked")
        if not isinstance(params,list):
            raise PreflightError("invalid_rpc_params")
        req=Request(self._url,data=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode(),
                    headers={"Content-Type":"application/json"},method="POST")
        try:
            with self._opener.open(req,timeout=8) as res:
                raw=res.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:
                raise ValueError()
            data=json.loads(raw)
            if (not isinstance(data,dict) or data.get("jsonrpc")!="2.0" or data.get("id")!=1
                    or "error" in data or "result" not in data):
                raise ValueError()
            return data["result"]
        except (OSError,ValueError):
            # Error responses and URLs may contain RPC credentials; never echo them.
            raise PreflightError(f"rpc_failed_{method}") from None

def preflight(profile, rpc):
    chain=quantity(rpc("eth_chainId",[]))
    if chain!=profile["chain_id"]:
        raise PreflightError("chain_id_mismatch")
    block=rpc("eth_getBlockByNumber",["0x0",False])
    if not isinstance(block,dict) or block.get("number")!="0x0" or not isinstance(block.get("hash"),str) or block["hash"].lower()!=profile["genesis_hash"].lower():
        raise PreflightError("genesis_hash_mismatch")
    wallets={}
    for role,address in profile["wallets"].items():
        amount=quantity(rpc("eth_getBalance",[address,"latest"]))
        wallets[role]={"address":address,"native_wei":str(amount),
                       "at_or_above_configured_threshold":amount>=profile["min_native_wei"]}
    contracts={}
    for kind,address in profile["contracts"].items():
        code=rpc("eth_getCode",[address,"latest"])
        if not isinstance(code,str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*",code):
            raise PreflightError("invalid_contract_code")
        contracts[kind]={"address":address,"code_present":len(code)>2}
    return {"mode":"evm_testnet_readonly","chain_id":chain,"genesis_hash":profile["genesis_hash"],
            "wallets":wallets,"contracts":contracts,"broadcast":False,
            "ready_for_further_review":wallets["operator"]["at_or_above_configured_threshold"]
                  and all(v["code_present"] for v in contracts.values())}

def local_key_check(path, expected):
    if not isinstance(expected,str) or not ADDRESS.fullmatch(expected):
        raise PreflightError("invalid_expected_address")
    try:
        fd=os.open(Path(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid!=os.getuid():
                raise PreflightError("key_file_must_be_owner_only")
            raw=f.read(81)
        if len(raw)>80:
            raise PreflightError("invalid_local_key")
        raw=raw.strip()
        if not re.fullmatch(rb"(?:0x)?[0-9a-fA-F]{64}",raw):
            raise PreflightError("invalid_local_key")
        address=Account.from_key(raw.decode()).address
    except PreflightError:
        raise
    except Exception:
        raise PreflightError("invalid_or_unreadable_local_key") from None
    if address.lower()!=expected.lower():
        raise PreflightError("wallet_address_mismatch")
    return {"address":address,"matches":True,"network_accessed":False}

def simulate_wallets():
    wallets={role:Account.create() for role in ROLES}
    addresses={role:w.address for role,w in wallets.items()}
    # Only process-local random keys; fixed domain-separated demo message, not a transaction.
    message=encode_defunct(text="DATADANCE FIXTURE ONLY: multi-wallet self-test v1")
    sig=wallets["operator"].sign_message(message).signature
    recovered=Account.recover_message(message,signature=sig)
    return {"mode":"offline_fixture","wallets":addresses,"unique_roles":len(set(addresses.values()))==3,
            "operator_signature_verified":recovered==addresses["operator"],
            "not_approver_signature":recovered!=addresses["approver"],"broadcast":False}

def runtime_value(name, env_file=None):
    if os.environ.get(name):
        return os.environ[name]
    if env_file is None:
        return ""
    file=Path(env_file)
    if not file.is_file():
        raise PreflightError("env_file_not_found")
    try:
        # Never source executable shell content or interpolate nested variables.
        return dotenv_values(file,interpolate=False).get(name) or ""
    except (OSError,ValueError):
        raise PreflightError("invalid_env_file") from None

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("simulate-wallets")
    live=sub.add_parser("preflight")
    live.add_argument("--config",required=True)
    live.add_argument("--env-file")
    check=sub.add_parser("check-local-key")
    check.add_argument("--key-file")
    check.add_argument("--env-file")
    check.add_argument("--expected-address",required=True)
    args=p.parse_args(argv)
    try:
        if args.command=="simulate-wallets":
            result=simulate_wallets()
        elif args.command=="check-local-key":
            key_file=args.key_file or runtime_value("MERCHANT_TESTNET_KEY_FILE",args.env_file)
            if not key_file: raise PreflightError("set_local_key_file_path")
            result=local_key_check(key_file,args.expected_address)
        else:
            profile=load_profile(args.config)
            result=preflight(profile,Rpc(runtime_value(profile["rpc_url_env"],args.env_file)))
        print(json.dumps(result,indent=2))
        return 2 if result.get("ready_for_further_review") is False else 0
    except PreflightError as exc:
        print(json.dumps({"error":str(exc),"broadcast":False}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())

"""Check optional log metadata against an already validated parent receipt."""
from dataclasses import dataclass
import re


class LogConflict(ValueError):
    pass


def _height(value):
    if type(value) is int:
        return value
    if isinstance(value, str):
        if re.fullmatch("0x[0-9a-fA-F]{1,16}", value):
            return int(value, 16)
        if re.fullmatch("[0-9]{1,20}", value):
            return int(value)
    return None


@dataclass(frozen=True)
class LogIdentity:
    tx: str
    block_hash: str
    height: int

    def check(self, row, log):
        # Explore may supply metadata on the wrapper, inside c_logs, or both.
        # Check every present alias. Never let a good one mask a conflicting one.
        for item in ((row,) if row is log else (row, log)):
            for keys, expected, reason in (
                (("transactionHash", "transaction_hash", "c_tx_hash"), self.tx, "log_transaction_mismatch"),
                (("blockHash", "block_hash", "c_block_hash"), self.block_hash, "log_block_hash_mismatch"),
            ):
                for key in keys:
                    if key in item and (not isinstance(item[key], str) or item[key].lower() != expected):
                        raise LogConflict(reason)
            for key in ("blockNumber", "block_number", "c_block"):
                if key in item and _height(item[key]) != self.height:
                    raise LogConflict("log_block_number_mismatch")

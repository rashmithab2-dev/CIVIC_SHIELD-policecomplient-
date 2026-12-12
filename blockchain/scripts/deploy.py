import json
import os
from web3 import Web3

GANACHE_URL = os.getenv("GANACHE_URL", "http://127.0.0.1:7545")
CONTRACT_JSON = os.path.join(os.path.dirname(__file__), "..", "artifacts", "CivicShieldComplaint.json")

web3 = Web3(Web3.HTTPProvider(GANACHE_URL))
if not web3.is_connected():
    raise SystemExit("Ganache is not reachable")

with open(CONTRACT_JSON, "r", encoding="utf-8") as stream:
    artifact = json.load(stream)

account = web3.eth.accounts[0]
contract = web3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
tx_hash = contract.constructor().transact({"from": account})
receipt = web3.eth.wait_for_transaction_receipt(tx_hash)
print(f"Contract deployed at: {receipt.contractAddress}")

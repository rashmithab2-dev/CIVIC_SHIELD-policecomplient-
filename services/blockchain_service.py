import json
import os
from datetime import datetime, timezone


class BlockchainUnavailableError(RuntimeError):
    pass


def get_web3(app):
    try:
        from web3 import Web3
    except ImportError:
        raise BlockchainUnavailableError(
            "Web3.py is not installed. Install requirements.txt and configure Ganache."
        )
    web3 = Web3(Web3.HTTPProvider(app.config["GANACHE_URL"]))
    if not web3.is_connected():
        raise BlockchainUnavailableError(
            "Ganache is not reachable. Start Ganache and verify GANACHE_URL."
        )
    return web3


def load_contract(app):
    address = app.config.get("BLOCKCHAIN_CONTRACT_ADDRESS")
    if not address:
        raise BlockchainUnavailableError(
            "BLOCKCHAIN_CONTRACT_ADDRESS is not configured. Deploy the smart contract."
        )
    web3 = get_web3(app)
    artifact_path = os.path.join(app.root_path, "blockchain", "artifacts", "CivicShieldComplaint.json")
    if not os.path.exists(artifact_path):
        raise BlockchainUnavailableError(
            "Contract artifact not found. Compile with npm and deploy with the supplied script."
        )
    with open(artifact_path, "r", encoding="utf-8") as stream:
        artifact = json.load(stream)
    abi = artifact.get("abi")
    if not abi:
        raise BlockchainUnavailableError("Contract artifact does not contain an ABI.")
    return web3, web3.eth.contract(address=address, abi=abi)


def account(web3, app):
    configured = app.config.get("BLOCKCHAIN_ACCOUNT")
    if configured:
        return configured
    accounts = web3.eth.accounts
    if not accounts:
        raise BlockchainUnavailableError("Ganache returned no accounts.")
    return accounts[0]


def send_contract_transaction(app, contract_call, value=None):
    web3 = get_web3(app)
    sender = account(web3, app)
    kwargs = {
        "from": sender,
        "gas": 500000,
    }
    tx_hash = contract_call().transact(kwargs)
    receipt = web3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    if receipt.status != 1:
        raise RuntimeError("Blockchain transaction reverted.")
    return tx_hash.hex(), receipt


def safe_timestamp(receipt, web3):
    try:
        block = web3.eth.get_block(receipt.blockNumber)
        return datetime.fromtimestamp(block.timestamp, tz=timezone.utc)
    except Exception:
        return None

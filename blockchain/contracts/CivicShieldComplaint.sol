// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract CivicShieldComplaint {
    address public owner;

    struct ComplaintRecord {
        bytes32 hashValue;
        uint256 registeredAt;
        bool exists;
    }

    mapping(string => ComplaintRecord) private complaints;
    mapping(uint256 => bytes32) private evidenceHashes;
    mapping(string => bytes32[]) private auditEvents;

    event ComplaintRegistered(string indexed complaintReference, bytes32 hashValue, uint256 timestamp);
    event EvidenceRegistered(uint256 indexed evidenceId, bytes32 hashValue, uint256 timestamp);
    event AuditEventRegistered(string indexed complaintReference, bytes32 eventHash, uint256 timestamp);

    modifier onlyOwner() {
        require(msg.sender == owner, "Unauthorized");
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    function registerComplaint(string calldata complaintReference, bytes32 hashValue) external onlyOwner {
        require(bytes(complaintReference).length > 0, "Reference required");
        require(!complaints[complaintReference].exists, "Complaint already registered");
        require(hashValue != bytes32(0), "Hash required");
        complaints[complaintReference] = ComplaintRecord(hashValue, block.timestamp, true);
        emit ComplaintRegistered(complaintReference, hashValue, block.timestamp);
    }

    function registerEvidence(uint256 evidenceId, bytes32 hashValue) external onlyOwner {
        require(evidenceId > 0, "Evidence ID required");
        require(evidenceHashes[evidenceId] == bytes32(0), "Evidence already registered");
        require(hashValue != bytes32(0), "Hash required");
        evidenceHashes[evidenceId] = hashValue;
        emit EvidenceRegistered(evidenceId, hashValue, block.timestamp);
    }

    function registerAuditEvent(string calldata complaintReference, bytes32 eventHash) external onlyOwner {
        require(bytes(complaintReference).length > 0, "Reference required");
        require(complaints[complaintReference].exists, "Complaint not registered");
        require(eventHash != bytes32(0), "Event hash required");
        auditEvents[complaintReference].push(eventHash);
        emit AuditEventRegistered(complaintReference, eventHash, block.timestamp);
    }

    function getComplaint(string calldata complaintReference)
        external view returns (bytes32 hashValue, uint256 registeredAt, bool exists) {
        ComplaintRecord memory record = complaints[complaintReference];
        return (record.hashValue, record.registeredAt, record.exists);
    }

    function verifyEvidence(uint256 evidenceId, bytes32 hashValue)
        external view returns (bool) {
        return evidenceHashes[evidenceId] != bytes32(0)
            && evidenceHashes[evidenceId] == hashValue;
    }

    function getAuditEvent(string calldata complaintReference, uint256 index)
        external view returns (bytes32) {
        require(index < auditEvents[complaintReference].length, "Audit event not found");
        return auditEvents[complaintReference][index];
    }

    function getAuditEventCount(string calldata complaintReference)
        external view returns (uint256) {
        return auditEvents[complaintReference].length;
    }
}

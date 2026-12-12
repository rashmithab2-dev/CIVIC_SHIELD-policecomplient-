const fs = require("fs");
const path = require("path");
const solc = require("solc");

const sourcePath = path.join(__dirname, "..", "contracts", "CivicShieldComplaint.sol");
const source = fs.readFileSync(sourcePath, "utf8");
const input = {
  language: "Solidity",
  sources: {
    "CivicShieldComplaint.sol": { content: source },
  },
  settings: {
    outputSelection: {
      "*": { "*": ["abi", "evm.bytecode"] },
    },
  },
};

const output = JSON.parse(solc.compile(JSON.stringify(input)));
if (output.errors) {
  const severe = output.errors.filter((error) => error.severity === "error");
  if (severe.length) {
    console.error(severe.map((error) => error.formattedMessage).join("\n"));
    process.exit(1);
  }
}

const contract = output.contracts["CivicShieldComplaint.sol"]["CivicShieldComplaint"];
const artifact = {
  contractName: "CivicShieldComplaint",
  abi: contract.abi,
  bytecode: "0x" + contract.evm.bytecode.object,
};
const outputDir = path.join(__dirname, "..", "artifacts");
fs.mkdirSync(outputDir, { recursive: true });
fs.writeFileSync(
  path.join(outputDir, "CivicShieldComplaint.json"),
  JSON.stringify(artifact, null, 2),
);
console.log("Compiled blockchain/artifacts/CivicShieldComplaint.json");

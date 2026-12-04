const fs = require("fs");
exports.run = async function () {
  const vscode = require("vscode");
  fs.writeFileSync(process.env.DX_PROBE_OUT, JSON.stringify({ version: vscode.version, ok: true }));
};
